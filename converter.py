from __future__ import annotations

import argparse
import os
import struct
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from Crypto.Cipher import AES


AES_KEY = b"3962776754555883"
HEADER_SIZE = 1_024
DECLARED_GAME_DATA_SIZE = 3_097_152
PC_SAVE_SIZE = HEADER_SIZE + DECLARED_GAME_DATA_SIZE
PS5_GAMEDATA_SIZE = 3_145_728
SLOT_METADATA_SIZE = 720


class ConversionError(Exception):
    """Erro de entrada ou de conversão que pode ser corrigido pelo usuário."""


@dataclass(frozen=True)
class SaveHeader:
    version: int
    declared_game_data_size: int
    metadata_text_size: int
    protagonist: int
    character_name: str
    play_time_seconds: float
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int
    raw_text: str

    @property
    def save_datetime(self) -> datetime:
        return datetime(
            self.year,
            self.month,
            self.day,
            self.hour,
            self.minute,
            self.second,
        )


def _split_top_level_fields(text: str) -> list[str]:
    """Divide o cabeçalho por vírgulas, preservando grupos entre chaves."""
    fields: list[str] = []
    start = 0
    depth = 0

    for index, character in enumerate(text):
        if character in "{[(":
            depth += 1
        elif character in "}])":
            depth -= 1
            if depth < 0:
                raise ConversionError("O cabeçalho contém delimitadores inválidos.")
        elif character == "," and depth == 0:
            fields.append(text[start:index].strip())
            start = index + 1

    if depth != 0:
        raise ConversionError("O cabeçalho contém um grupo não finalizado.")

    fields.append(text[start:].strip())
    return fields


def parse_save_header(data: bytes) -> SaveHeader:
    """Lê e valida os metadados textuais no início do gamedata."""
    if len(data) < HEADER_SIZE:
        raise ConversionError(
            f"O arquivo é menor que o cabeçalho esperado de {HEADER_SIZE} bytes."
        )

    raw_header = data[:HEADER_SIZE].split(b"\0", 1)[0]
    try:
        header_text = raw_header.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConversionError(
            "O cabeçalho não é texto UTF-8. O arquivo provavelmente ainda está "
            "criptografado."
        ) from error

    fields = _split_top_level_fields(header_text)
    if len(fields) < 18:
        raise ConversionError(
            f"O cabeçalho possui {len(fields)} campos; eram esperados pelo menos 18."
        )

    try:
        header = SaveHeader(
            version=int(fields[0]),
            declared_game_data_size=int(fields[1]),
            metadata_text_size=int(fields[2]),
            protagonist=int(fields[3]),
            character_name=fields[4].strip(),
            play_time_seconds=float(fields[5]),
            year=int(fields[11]),
            month=int(fields[12]),
            day=int(fields[13]),
            hour=int(fields[14]),
            minute=int(fields[15]),
            second=int(fields[16]),
            raw_text=header_text,
        )
        header.save_datetime
    except (ValueError, OverflowError) as error:
        raise ConversionError(
            "O cabeçalho contém números ou uma data inválida."
        ) from error

    if header.version != 5:
        raise ConversionError(
            f"Versão de save não suportada: {header.version}; era esperada a versão 5."
        )
    if header.declared_game_data_size != DECLARED_GAME_DATA_SIZE:
        raise ConversionError(
            "O tamanho declarado no cabeçalho é "
            f"{header.declared_game_data_size}; era esperado "
            f"{DECLARED_GAME_DATA_SIZE}."
        )
    if not header.character_name:
        raise ConversionError("O nome do personagem está vazio no cabeçalho.")
    if header.play_time_seconds < 0:
        raise ConversionError("O tempo de jogo não pode ser negativo.")

    return header


def prepare_pc_plaintext(data: bytes) -> tuple[bytes, SaveHeader]:
    """Valida o gamedata descriptografado e remove o preenchimento do PS5."""
    if b"pfsSKKey" in data[:0x1000]:
        raise ConversionError(
            "Este arquivo é uma imagem PFS criptografada. Exporte primeiro o "
            "gamedata.bin descriptografado no PS5."
        )
    if len(data) < PC_SAVE_SIZE:
        raise ConversionError(
            f"O arquivo possui {len(data)} bytes; são necessários pelo menos "
            f"{PC_SAVE_SIZE}."
        )
    if len(data) not in (PC_SAVE_SIZE, PS5_GAMEDATA_SIZE):
        raise ConversionError(
            f"Tamanho de gamedata não suportado: {len(data)} bytes. Eram esperados "
            f"{PS5_GAMEDATA_SIZE} bytes para PS5 ou {PC_SAVE_SIZE} bytes sem padding."
        )

    header = parse_save_header(data)
    padding = data[PC_SAVE_SIZE:]
    if any(padding):
        first_nonzero = next(
            index for index, value in enumerate(padding, start=PC_SAVE_SIZE) if value
        )
        raise ConversionError(
            "A área que deveria conter apenas padding possui dados no offset "
            f"0x{first_nonzero:X}. A conversão foi cancelada para evitar perda."
        )

    return data[:PC_SAVE_SIZE], header


def encrypt_pc_save(plaintext: bytes) -> bytes:
    """Criptografa o save no formato AES-128-ECB usado pela versão de PC."""
    if len(plaintext) != PC_SAVE_SIZE:
        raise ConversionError(
            f"O plaintext do PC deve possuir exatamente {PC_SAVE_SIZE} bytes."
        )
    if len(plaintext) % AES.block_size:
        raise ConversionError("O tamanho do plaintext não é múltiplo do bloco AES.")

    return AES.new(AES_KEY, AES.MODE_ECB).encrypt(plaintext)


def _write_fixed_text(
    target: bytearray, offset: int, size: int, text: str, field_name: str
) -> None:
    encoded = text.encode("utf-8")
    if b"\0" in encoded:
        raise ConversionError(f"O campo {field_name} contém um byte nulo.")
    if len(encoded) >= size:
        raise ConversionError(
            f"O campo {field_name} ocupa {len(encoded)} bytes, mas o limite é "
            f"{size - 1}."
        )

    target[offset : offset + size] = bytes(size)
    target[offset : offset + len(encoded)] = encoded


def _format_play_time(play_time_seconds: float) -> str:
    total_minutes = int(play_time_seconds // 60)
    hours, minutes = divmod(total_minutes, 60)

    if hours:
        return f"{hours}Hours{minutes}Minutes"
    return f"{minutes}Minutes"


def build_slot_metadata(
    header: SaveHeader, slot: int, template: bytes | None = None
) -> bytes:
    """Gera o arquivo slot_NNNN.bin não criptografado usado pelo PC."""
    if not 0 <= slot <= 99:
        raise ConversionError("O número do slot deve estar entre 0 e 99.")
    if template is not None and len(template) != SLOT_METADATA_SIZE:
        raise ConversionError(
            f"O template de slot possui {len(template)} bytes; eram esperados "
            f"{SLOT_METADATA_SIZE}."
        )

    metadata = bytearray(template if template is not None else bytes(SLOT_METADATA_SIZE))
    _write_fixed_text(metadata, 0x000, 64, f"#{slot:02d} Unused text", "título")
    _write_fixed_text(metadata, 0x040, 128, header.character_name, "nome")
    _write_fixed_text(
        metadata,
        0x0C0,
        512,
        f"\nPlay Time\u3000{_format_play_time(header.play_time_seconds)}",
        "detalhes",
    )

    # Os quatro bytes em 0x2C4 parecem representar uma fração de segundo.
    struct.pack_into("<I", metadata, 0x2C4, 0)

    # O jogo grava o horário local do cabeçalho como timestamp Unix.
    timestamp = int(header.save_datetime.timestamp())
    struct.pack_into("<q", metadata, 0x2C8, timestamp)
    return bytes(metadata)


def _atomic_write(path: Path, data: bytes) -> None:
    """Grava um arquivo completo e o substitui somente após sucesso."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary_path = Path(temporary_name)

    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def convert_save(
    input_path: Path,
    output_directory: Path,
    slot: int,
    slot_template_path: Path | None = None,
    overwrite: bool = False,
) -> tuple[Path, Path, SaveHeader]:
    """Converte um gamedata de PS5 e retorna os dois arquivos criados."""
    try:
        input_data = input_path.read_bytes()
    except OSError as error:
        raise ConversionError(f"Não foi possível ler {input_path}: {error}") from error

    plaintext, header = prepare_pc_plaintext(input_data)
    encrypted_save = encrypt_pc_save(plaintext)

    template = None
    if slot_template_path is not None:
        try:
            template = slot_template_path.read_bytes()
        except OSError as error:
            raise ConversionError(
                f"Não foi possível ler o template {slot_template_path}: {error}"
            ) from error

    slot_metadata = build_slot_metadata(header, slot, template)
    save_path = output_directory / f"{slot:04d}.bin"
    metadata_path = output_directory / f"slot_{slot:04d}.bin"

    existing = [path for path in (save_path, metadata_path) if path.exists()]
    if existing and not overwrite:
        names = ", ".join(str(path) for path in existing)
        raise ConversionError(
            f"Os arquivos de saída já existem: {names}. Use --overwrite para substituí-los."
        )

    _atomic_write(save_path, encrypted_save)
    _atomic_write(metadata_path, slot_metadata)
    return save_path, metadata_path, header


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Converte um gamedata.bin descriptografado de Digimon Story: "
            "Time Stranger no PS5 para o formato de save do PC."
        )
    )
    parser.add_argument(
        "input",
        type=Path,
        help="caminho para o gamedata.bin descriptografado do PS5",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=Path("output"),
        help="diretório de saída (padrão: ./output)",
    )
    parser.add_argument(
        "--slot",
        "-s",
        type=int,
        default=0,
        help="slot de destino entre 0 e 99 (padrão: 0)",
    )
    parser.add_argument(
        "--slot-template",
        type=Path,
        help="slot_NNNN.bin de PC opcional usado como template",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="permite substituir arquivos existentes no diretório de saída",
    )
    return parser


def main(arguments: list[str] | None = None) -> int:
    parser = build_argument_parser()
    options = parser.parse_args(arguments)

    try:
        save_path, metadata_path, header = convert_save(
            input_path=options.input,
            output_directory=options.output,
            slot=options.slot,
            slot_template_path=options.slot_template,
            overwrite=options.overwrite,
        )
    except ConversionError as error:
        parser.exit(1, f"erro: {error}\n")

    print(f"Personagem: {header.character_name}")
    print(f"Tempo de jogo: {_format_play_time(header.play_time_seconds)}")
    print(f"Save convertido: {save_path}")
    print(f"Metadados do slot: {metadata_path}")
    print("Mantenha o sysdata_dx11.bin existente no PC.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
