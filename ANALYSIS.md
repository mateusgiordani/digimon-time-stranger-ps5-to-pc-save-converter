# Análise técnica da conversão de save — Digimon Story: Time Stranger

Data da análise: 12 de julho de 2026

## Resumo

Os saves de PS5 não são diretamente compatíveis com a versão de PC porque cada plataforma aplica um empacotamento diferente:

- PS5: imagem PFS criptografada pelo sistema do PlayStation;
- PC: payload do jogo criptografado com AES-128-ECB e metadados separados.

Depois de remover a camada PFS no próprio PS5, o `gamedata.bin` encontrado dentro do contêiner usa a mesma estrutura e os mesmos offsets do save de PC descriptografado. A conversão do conteúdo principal não exige remapeamento de campos: basta validar, remover o padding exclusivo do PS5 e aplicar a criptografia do PC.

O PC também exige um arquivo de metadados `slot_NNNN.bin`, que é gerado a partir do cabeçalho textual do `gamedata.bin`.

## Arquivos analisados

### PC

| Arquivo | Tamanho | Finalidade |
| --- | ---: | --- |
| `0000.bin` | 3.098.176 bytes | Conteúdo principal do slot |
| `0001.bin` | 3.098.176 bytes | Conteúdo principal do slot |
| `slot_0000.bin` | 720 bytes | Metadados não criptografados |
| `slot_0001.bin` | 720 bytes | Metadados não criptografados |
| `sysdata_dx11.bin` | 992 bytes | Configurações e dados específicos do PC |

As cópias analisadas eram idênticas aos arquivos presentes na pasta de save instalada do jogo.

### PS5 criptografado

| Arquivo | Tamanho |
| --- | ---: |
| `sdimg_0000.bin` | 6.291.456 bytes |
| `sdimg_0001.bin` | 6.291.456 bytes |
| `sdimg_sce_bu_0000.bin` | 6.291.456 bytes |
| `sdimg_sce_bu_0001.bin` | 6.291.456 bytes |
| `sdimg_sce_bu_sysdata.bin` | 6.291.456 bytes |
| `sdimg_sysdata.bin` | 6.291.456 bytes |

Os seis arquivos possuem hashes SHA-256 diferentes e entropia próxima do máximo, comportamento esperado de conteúdo criptografado.

### PS5 descriptografado

| Origem | Arquivo interno | Tamanho | Finalidade |
| --- | --- | ---: | --- |
| `sdimg_0000_dec` | `gamedata.bin` | 3.145.728 bytes (`0x300000`) | Slot principal |
| `sdimg_0001_dec` | `gamedata.bin` | 3.145.728 bytes (`0x300000`) | Slot principal |
| `sdimg_sce_bu_0000_dec` | `gamedata.bin` | 3.145.728 bytes (`0x300000`) | Backup do slot 0 |
| `sdimg_sce_bu_0001_dec` | `gamedata.bin` | 3.145.728 bytes (`0x300000`) | Backup do slot 1 |
| `sdimg_sysdata_dec` | `sysdata.bin` | 262.144 bytes (`0x40000`) | Dados de sistema do PS5 |
| `sdimg_sce_bu_sysdata_dec` | `sysdata.bin` | 262.144 bytes (`0x40000`) | Backup dos dados de sistema |

Cada exportação também contém `icon0.png`, `keystone` e `param.sfo` em `sce_sys`. Esses arquivos pertencem ao contêiner PlayStation e não são usados pelo PC.

## Camada de criptografia do PS5

As imagens `sdimg` contêm o marcador `pfsSKKey` no offset `0x800`. O bloco associado possui material de chave selada usado pelo PlayStation File System.

O formato observado inclui:

- magic `pfsSKKey`;
- identificação do keyset;
- vetor de inicialização;
- chave selada criptografada;
- digest de integridade.

Essa não é uma chave AES diretamente utilizável no PC. A chave é protegida pelo sistema seguro do PlayStation, e a imagem precisa ser montada ou exportada por um PS5 compatível. O conversor detecta `pfsSKKey` e rejeita a entrada para evitar que uma imagem ainda criptografada produza saída inválida.

Ferramenta indicada para a etapa: [Garlic SaveMgr](https://git.etawen.dev/earthonion/garlic-savemgr).

O Apollo Save Tool atende principalmente saves de PS4 e não substitui uma ferramenta capaz de descriptografar saves nativos de PS5.

## Criptografia do PC

Os arquivos principais e o `sysdata_dx11.bin` do PC usam:

- algoritmo: AES-128;
- modo: ECB;
- padding: nenhum;
- chave ASCII: `3962776754555883`;
- chave hexadecimal: `33393632373736373534353535383833`.

A chave foi confirmada no executável analisado no offset `0x1AB20B0`.

O vetor conhecido para um bloco de 16 bytes zero é:

```text
AES-128-ECB(
  chave = 33393632373736373534353535383833,
  bloco = 00000000000000000000000000000000
) = 95e70ea56ab35c41c738f8a4bb0ec6f8
```

Esse ciphertext era o bloco mais repetido no save de PC, confirmando o modo ECB e a chave. A descriptografia revelou texto, estruturas e dados válidos do jogo.

Comandos equivalentes em OpenSSL:

```powershell
openssl enc -d -aes-128-ecb -K 33393632373736373534353535383833 -in 0000.bin -out 0000.decrypted.bin -nopad
```

```powershell
openssl enc -e -aes-128-ecb -K 33393632373736373534353535383833 -in 0000.decrypted.bin -out 0000.bin -nopad
```

O projeto usa `pycryptodome`; OpenSSL é apenas uma alternativa para inspeção manual.

## Estrutura do payload principal

O `gamedata.bin` descriptografado começa com um cabeçalho textual UTF-8 terminado em byte zero. Exemplo:

```text
5, 3097152, 176, 1, Kanan , 207311.418305, 300, 3001,
{ 302, 683, 85 }, {15, 4, 3 }, 0, 2026, 7, 1, 14, 26, 1, {0}
```

Campos usados pelo conversor:

- versão do formato;
- tamanho declarado do payload;
- personagem/protagonista;
- nome;
- tempo total de jogo;
- ano, mês, dia, hora, minuto e segundo.

O save de PC descriptografado possui:

```text
1.024 bytes de cabeçalho
+
3.097.152 bytes declarados de dados
=
3.098.176 bytes (0x2F4640)
```

O `gamedata.bin` do PS5 possui `3.145.728` bytes (`0x300000`). Os `47.552` bytes após o tamanho esperado pelo PC são todos zero.

## Evidências de compatibilidade estrutural

- O tamanho de dados declarado no cabeçalho é `3.097.152` nas duas plataformas.
- O cabeçalho ocupa os mesmos 1.024 bytes.
- Strings compartilhadas como `cam01_railcam` e `followcam_default_loc` aparecem nos mesmos offsets.
- Saves de momentos muito diferentes apresentaram 97,3% de bytes iguais nas mesmas posições, principalmente estrutura fixa e áreas não utilizadas.
- O último byte não zero do PS5 ocorre antes do ponto de corte exigido pelo PC.
- Todos os 47.552 bytes removidos são zero.
- Após criptografar uma conversão real e descriptografá-la novamente, o resultado foi idêntico, byte por byte, ao primeiro bloco de 3.098.176 bytes do `gamedata.bin`.

Esses resultados indicam que não é necessário converter endianness, IDs, listas de Digimon, missões ou outros campos internos.

## Backups internos do PS5

Os payloads descriptografados dos backups eram cópias exatas dos principais:

- `sdimg_0000_dec/gamedata.bin` igual a `sdimg_sce_bu_0000_dec/gamedata.bin`;
- `sdimg_0001_dec/gamedata.bin` igual a `sdimg_sce_bu_0001_dec/gamedata.bin`;
- `sdimg_sysdata_dec/sysdata.bin` igual a `sdimg_sce_bu_sysdata_dec/sysdata.bin`.

Somente o `gamedata.bin` principal do slot escolhido é necessário para converter.

## Metadados de slot do PC

O PC exige um arquivo não criptografado de 720 bytes para cada slot:

| Offset | Tamanho | Conteúdo |
| ---: | ---: | --- |
| `0x000` | 64 bytes | Título de exibição |
| `0x040` | 128 bytes | Nome do personagem |
| `0x0C0` | 512 bytes | Detalhes e tempo de jogo |
| `0x2C0` | 16 bytes | Metadados numéricos e timestamp |

O timestamp Unix de 64 bits fica no offset `0x2C8`. Nome, tempo e data são obtidos do cabeçalho do `gamedata.bin`.

Para o slot 0, os arquivos finais são:

```text
0000.bin
slot_0000.bin
```

Os dois arquivos representam um único slot e precisam ser copiados juntos.

## Dados de sistema

O `sysdata.bin` do PS5 possui 262.144 bytes. O `sysdata_dx11.bin` do PC possui 992 bytes e inclui configurações específicas da plataforma e do renderizador.

O conversor não transforma dados de sistema. O usuário deve preservar o `sysdata_dx11.bin` existente no PC ou deixar que o jogo crie um novo. Copiar o `sysdata.bin` do PS5 sobre ele produziria um arquivo incompatível.

## Processo de conversão implementado

```text
imagem PFS criptografada do PS5
    -> exportar/descriptografar em um PS5 compatível
    -> obter gamedata.bin
    -> validar tamanho de 3.145.728 bytes
    -> validar versão, tamanho e data do cabeçalho
    -> confirmar que o padding final contém apenas zeros
    -> cortar para 3.098.176 bytes
    -> criptografar com AES-128-ECB sem padding
    -> gerar NNNN.bin
    -> gerar slot_NNNN.bin a partir do cabeçalho
    -> preservar sysdata_dx11.bin do PC
```

Proteções implementadas:

- rejeição de imagem com marcador `pfsSKKey`;
- rejeição de arquivo com tamanho inesperado;
- rejeição de cabeçalho inválido ou versão desconhecida;
- rejeição de qualquer byte não zero na área removida;
- restrição de slot entre 0 e 99;
- validação dos limites dos campos textuais;
- gravação atômica dos arquivos;
- bloqueio de sobrescrita sem `--overwrite`;
- saída separada da pasta instalada do jogo.

## Validação automatizada

A suíte contém oito testes:

1. leitura do cabeçalho;
2. remoção segura do padding;
3. rejeição de padding não zero;
4. rejeição de imagem PFS;
5. vetor conhecido e ida e volta do AES;
6. estrutura do arquivo de metadados;
7. conversão completa;
8. proteção contra sobrescrita.

Resultado obtido durante a implementação:

```text
8 passed
Round-trip real: OK
Save PC: 3098176 bytes
Metadados: 720 bytes
```

A validação criptográfica e estrutural foi concluída. O carregamento, a gravação e o recarregamento dentro do jogo ainda devem ser confirmados pelo usuário em um slot descartável.

## Privacidade

Nenhum save foi incluído no código-fonte. As pastas de entrada, arquivos gerados e caches são ignorados pelo Git. Isso evita publicar progresso, nomes e outros dados pessoais presentes nos saves.

## Referências

- [MVGLTools](https://github.com/SydMontague/MVGLTools) — documentação da criptografia de save do PC.
- [PSDevWiki: Sealedkey / pfsSKKey](https://www.psdevwiki.com/ps4/Sealedkey_/_pfsSKKey) — estrutura da chave selada usada pelo PFS.
- [Garlic SaveMgr](https://git.etawen.dev/earthonion/garlic-savemgr) — gerenciamento e exportação de save no PS5.
