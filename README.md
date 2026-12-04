# Conversor de save do Digimon Story: Time Stranger — PS5 para PC

[![CI](https://github.com/mateusgiordani/digimon-time-stranger-ps5-to-pc-save-converter/actions/workflows/ci.yml/badge.svg)](https://github.com/mateusgiordani/digimon-time-stranger-ps5-to-pc-save-converter/actions/workflows/ci.yml)

Converte o `gamedata.bin` **já descriptografado** da versão de PS5 de Digimon Story: Time Stranger para os arquivos de save usados pela versão de PC.

> [!IMPORTANT]
> Este programa não quebra nem descriptografa a proteção PFS do PlayStation. A exportação descriptografada precisa ser feita previamente em um PS5 compatível.

O conversor:

- valida o tamanho e o cabeçalho do `gamedata.bin`;
- rejeita imagens PFS ainda criptografadas;
- verifica se o padding removido contém apenas zeros;
- remove o padding adicional do contêiner do PS5;
- criptografa o conteúdo com o algoritmo usado no PC;
- cria o arquivo de metadados `slot_NNNN.bin`;
- grava tudo em uma pasta separada, sem alterar diretamente o save instalado.

Os detalhes técnicos e as evidências da engenharia reversa estão em [ANALYSIS.md](ANALYSIS.md).

## Estado do projeto

- Conversão estrutural: implementada.
- Validação criptográfica de ida e volta: aprovada.
- Testes automatizados: [aprovados na CI](https://github.com/mateusgiordani/digimon-time-stranger-ps5-to-pc-save-converter/actions/workflows/ci.yml).
- Validação dentro do jogo: deve ser feita pelo usuário em um slot descartável antes de substituir saves importantes.

## Formatos e criptografias

### Contêiner do PS5

O save bruto do PS5 é uma imagem PFS (PlayStation File System) criptografada. Nos arquivos analisados:

- tamanho: `6.291.456` bytes;
- marcador `pfsSKKey` no offset `0x800`;
- chave selada protegida pelo sistema seguro do PlayStation;
- conteúdo com entropia próxima do máximo, indicando criptografia.

A chave AES do jogo para PC não descriptografa esse contêiner. É necessário montar ou exportar o save usando o próprio PS5, por exemplo com o [Garlic SaveMgr](https://git.etawen.dev/earthonion/garlic-savemgr) em um console compatível.

Depois da exportação, o arquivo necessário é:

```text
sdimg_NNNN_dec/
└── gamedata.bin
```

Os arquivos `sce_sys`, `param.sfo`, `keystone`, `icon0.png` e `sysdata.bin` do PS5 não são entradas do conversor.

### Save do PC

O arquivo principal do PC usa:

- algoritmo: AES-128;
- modo: ECB;
- padding criptográfico: nenhum;
- chave ASCII: `3962776754555883`;
- chave hexadecimal: `33393632373736373534353535383833`;
- tamanho final: `3.098.176` bytes.

O `slot_NNNN.bin` tem 720 bytes, contém nome, tempo de jogo e data, e não é criptografado.

O `sysdata_dx11.bin` contém configurações específicas do PC. Ele deve ser preservado e nunca substituído pelo `sysdata.bin` do PS5.

## Ferramentas necessárias

### Para obter o save descriptografado do PS5

- PS5 compatível com execução de homebrew;
- [Garlic SaveMgr](https://git.etawen.dev/earthonion/garlic-savemgr), ou outra ferramenta capaz de exportar save nativo de PS5 já montado/descriptografado;
- dispositivo USB, FTP ou outro método de transferência para copiar o `gamedata.bin` ao PC.

O Apollo Save Tool é voltado principalmente a saves de PS4 e não resolve, sozinho, a descriptografia de um save nativo de PS5.

### Para executar o conversor

- Python 3.10 ou superior;
- pacote Python `pycryptodome`.

Instale a dependência:

```powershell
python -m pip install -r requirements.txt
```

### Ferramenta opcional para inspeção manual

O OpenSSL pode descriptografar e criptografar manualmente os arquivos do PC:

```powershell
openssl enc -d -aes-128-ecb -K 33393632373736373534353535383833 -in 0000.bin -out 0000.decrypted.bin -nopad
```

```powershell
openssl enc -e -aes-128-ecb -K 33393632373736373534353535383833 -in 0000.decrypted.bin -out 0000.bin -nopad
```

O OpenSSL não é necessário para usar `converter.py`.

## Processo completo

1. Faça backup dos saves originais do PS5 e do PC.
2. Exporte o save descriptografado no PS5.
3. Localize o `gamedata.bin` do slot desejado.
4. Instale as dependências do projeto.
5. Execute o conversor indicando o slot de destino.
6. Confira os dois arquivos criados na pasta de saída.
7. Feche o jogo no PC.
8. Copie os dois arquivos gerados para a pasta de save do PC.
9. Preserve o `sysdata_dx11.bin` existente.
10. Abra o jogo e teste o save convertido.
11. Faça um novo save em outro slot antes de considerar a conversão validada.

Internamente, o programa executa:

```text
gamedata.bin descriptografado do PS5 (3.145.728 bytes)
    -> valida cabeçalho e padding
    -> remove 47.552 bytes de padding zero
    -> obtém o plaintext de PC (3.098.176 bytes)
    -> aplica AES-128-ECB sem padding
    -> gera NNNN.bin
    -> extrai nome, tempo e data do cabeçalho
    -> gera slot_NNNN.bin
```

## Uso

Conversão básica para o slot 0:

```powershell
python converter.py "caminho\para\gamedata.bin"
```

Escolhendo pasta de saída e slot:

```powershell
python converter.py "caminho\para\gamedata.bin" --output "output" --slot 3
```

Usando opcionalmente um arquivo de slot existente como modelo:

```powershell
python converter.py "caminho\para\gamedata.bin" `
  --output "output" `
  --slot 3 `
  --slot-template "caminho\para\slot_0003.bin"
```

Use `--overwrite` somente quando quiser substituir arquivos existentes na pasta de saída.

## Arquivos gerados

Para `--slot 3`:

```text
output/
├── 0003.bin
└── slot_0003.bin
```

Os dois arquivos representam um único slot:

- `0003.bin`: conteúdo real do save, criptografado para PC;
- `slot_0003.bin`: metadados exibidos na lista de saves.

## Instalação no PC

1. Feche o jogo.
2. Faça backup da pasta completa de saves.
3. Copie `NNNN.bin` e `slot_NNNN.bin` para essa pasta.
4. Não apague nem substitua `sysdata_dx11.bin`.
5. Inicie o jogo e carregue o slot convertido.

O programa não grava diretamente na pasta do jogo para reduzir o risco de perda de dados.

## Testes

A CI do GitHub Actions roda os mesmos testes a cada push e pull request (badge no topo). Para rodar localmente, instale o `pytest` e execute:

```powershell
python -m pytest
```

Os testes cobrem:

- leitura e validação do cabeçalho;
- rejeição de imagem PFS criptografada;
- validação do padding;
- vetor conhecido do AES;
- geração dos metadados do slot;
- proteção contra sobrescrita;
- conversão completa seguida de descriptografia e comparação byte a byte.

## Privacidade dos saves

As pastas de saves, arquivos convertidos e caches estão no `.gitignore`. Saves pessoais podem conter nome do personagem, progresso e outros dados do jogador e não devem ser enviados ao GitHub.

## Aviso

Use por sua conta e risco. Sempre mantenha backups. Este projeto não é afiliado à Bandai Namco, Media.Vision, Sony ou Valve.
