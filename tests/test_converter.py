from __future__ import annotations

import struct
from pathlib import Path

import pytest
from Crypto.Cipher import AES

from converter import (
    AES_KEY,
    PC_SAVE_SIZE,
    PS5_GAMEDATA_SIZE,
    SLOT_METADATA_SIZE,
    ConversionError,
    build_slot_metadata,
    convert_save,
    encrypt_pc_save,
    parse_save_header,
    prepare_pc_plaintext,
)


SAMPLE_HEADER = (
    "5, 3097152, 176, 1, Kanan , 207311.418305, 300, 3001, "
    "{ 302, 683, 85 }, {15, 4, 3 }, 0, 2026, 7, 1, 14, 26, 1, {0}"
)


def make_gamedata(header_text: str = SAMPLE_HEADER) -> bytes:
    data = bytearray(PS5_GAMEDATA_SIZE)
    encoded = header_text.encode("utf-8")
    data[: len(encoded)] = encoded
    return bytes(data)


def test_parse_save_header() -> None:
    header = parse_save_header(make_gamedata())

    assert header.version == 5
    assert header.declared_game_data_size == 3_097_152
    assert header.metadata_text_size == 176
    assert header.protagonist == 1
    assert header.character_name == "Kanan"
    assert header.play_time_seconds == pytest.approx(207_311.418305)
    assert (header.year, header.month, header.day) == (2026, 7, 1)
    assert (header.hour, header.minute, header.second) == (14, 26, 1)


def test_prepare_pc_plaintext_removes_only_zero_padding() -> None:
    gamedata = make_gamedata()
    plaintext, header = prepare_pc_plaintext(gamedata)

    assert len(plaintext) == PC_SAVE_SIZE
    assert plaintext == gamedata[:PC_SAVE_SIZE]
    assert header.character_name == "Kanan"


def test_prepare_pc_plaintext_rejects_nonzero_padding() -> None:
    gamedata = bytearray(make_gamedata())
    gamedata[-1] = 1

    with pytest.raises(ConversionError, match="padding"):
        prepare_pc_plaintext(bytes(gamedata))


def test_prepare_pc_plaintext_rejects_pfs_image() -> None:
    image = bytearray(PS5_GAMEDATA_SIZE)
    image[0x800 : 0x808] = b"pfsSKKey"

    with pytest.raises(ConversionError, match="PFS"):
        prepare_pc_plaintext(bytes(image))


def test_encrypt_pc_save_uses_confirmed_key_and_ecb_mode() -> None:
    plaintext = bytes(PC_SAVE_SIZE)
    encrypted = encrypt_pc_save(plaintext)

    assert encrypted[:16].hex() == "95e70ea56ab35c41c738f8a4bb0ec6f8"
    assert AES.new(AES_KEY, AES.MODE_ECB).decrypt(encrypted) == plaintext


def test_build_slot_metadata() -> None:
    header = parse_save_header(make_gamedata())
    metadata = build_slot_metadata(header, slot=7)

    assert len(metadata) == SLOT_METADATA_SIZE
    assert metadata[:64].split(b"\0", 1)[0] == b"#07 Unused text"
    assert metadata[0x40:0xC0].split(b"\0", 1)[0] == b"Kanan"
    assert (
        metadata[0xC0:0x2C0].split(b"\0", 1)[0].decode("utf-8")
        == "\nPlay Time\u300057Hours35Minutes"
    )
    assert struct.unpack_from("<I", metadata, 0x2C4)[0] == 0
    assert struct.unpack_from("<q", metadata, 0x2C8)[0] == int(
        header.save_datetime.timestamp()
    )


def test_convert_save_creates_decryptable_pc_files(tmp_path: Path) -> None:
    input_path = tmp_path / "gamedata.bin"
    output_directory = tmp_path / "converted"
    gamedata = make_gamedata()
    input_path.write_bytes(gamedata)

    save_path, metadata_path, header = convert_save(
        input_path=input_path,
        output_directory=output_directory,
        slot=3,
    )

    assert save_path.name == "0003.bin"
    assert metadata_path.name == "slot_0003.bin"
    assert header.character_name == "Kanan"
    assert save_path.stat().st_size == PC_SAVE_SIZE
    assert metadata_path.stat().st_size == SLOT_METADATA_SIZE
    assert (
        AES.new(AES_KEY, AES.MODE_ECB).decrypt(save_path.read_bytes())
        == gamedata[:PC_SAVE_SIZE]
    )


def test_convert_save_does_not_overwrite_by_default(tmp_path: Path) -> None:
    input_path = tmp_path / "gamedata.bin"
    output_directory = tmp_path / "converted"
    input_path.write_bytes(make_gamedata())
    convert_save(input_path, output_directory, slot=0)

    with pytest.raises(ConversionError, match="já existem"):
        convert_save(input_path, output_directory, slot=0)
