import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.hal.factory import get_hal
from tools.nfc._classic import run_dictionary_attack

_KEYS = [
    bytes.fromhex("FFFFFFFFFFFF"),
    bytes.fromhex("A0A1A2A3A4A5"),
    bytes.fromhex("000000000000"),
]


def test_attack_cracks_sectors_with_dictionary_keys():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0)
    assert result.sectors_total == 16
    assert result.sectors[0].cracked is True
    assert result.sectors[0].key == bytes.fromhex("FFFFFFFFFFFF")
    assert result.sectors[0].key_type == "A"
    assert result.sectors[1].cracked is True
    assert result.sectors[1].key == bytes.fromhex("A0A1A2A3A4A5")


def test_attack_leaves_sector_outside_dictionary_uncracked():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0)
    assert result.sectors[2].cracked is False
    assert result.sectors[2].blocks == {}


def test_attack_reads_every_block_of_a_cracked_sector():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0)
    sector0 = result.sectors[0]
    assert set(sector0.blocks.keys()) == {0, 1, 2, 3}
    for block in sector0.blocks.values():
        assert len(block) == 16


def test_attack_reveals_the_discovered_key_in_the_trailer():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0)
    trailer = result.sectors[0].blocks[3]
    assert trailer[0:6] == bytes.fromhex("FFFFFFFFFFFF")


def test_attack_with_no_matching_keys_cracks_nothing():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, [bytes.fromhex("DEADDEADDEAD")], timeout_s=10.0)
    assert result.sectors_found == 0


def test_attack_respects_the_timeout():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=0.0)
    assert result.truncated is True
    assert result.sectors_found == 0


def test_attack_calls_on_progress_per_sector():
    hal = get_hal()
    calls = []
    run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0,
                           on_progress=lambda done, total: calls.append((done, total)))
    assert calls[0] == (0, 16)
    assert calls[-1] == (15, 16)


def test_attack_can_be_stopped_early():
    hal = get_hal()
    result = run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0, stop=lambda: True)
    assert result.truncated is True
    assert result.sectors == {}


def test_attack_closes_the_session_when_done():
    import pytest
    hal = get_hal()
    run_dictionary_attack(hal, 64, _KEYS, timeout_s=10.0)
    with pytest.raises(RuntimeError):
        hal.nfc_mifare_classic_read_block(0)
