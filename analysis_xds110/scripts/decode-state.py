"""Decode the saved reference TCK edges and verify the final TAP state."""
import json
from pathlib import Path

NEXT = {1: (2, 1), 2: (2, 12), 12: (16, 13), 13: (17, 1), 16: (3, 8),
        3: (3, 8), 8: (5, 14), 5: (5, 10), 10: (3, 14), 14: (2, 12),
        17: (4, 9), 4: (4, 9), 9: (6, 15), 6: (6, 11), 11: (4, 15), 15: (2, 12)}


def decode(sample):
    state = sample["initial"]
    groups = []
    for edge in bytes.fromhex(sample["edges"]):
        if not groups or groups[-1][0] != state:
            groups.append([state, 0, 0, 0])
        group = groups[-1]
        group[2] |= ((edge >> 2) & 1) << group[1]
        group[3] |= ((edge >> 3) & 1) << group[1]
        group[1] += 1
        state = NEXT[state][(edge >> 1) & 1]
    return state, groups


if __name__ == "__main__":
    waves = Path(__file__).resolve().parents[1] / "target-waves.json"
    for sample in json.loads(waves.read_text()):
        final, groups = decode(sample)
        print(sample["name"], sample["initial"], final,
              [(s, n, hex(tdi), hex(tdo)) for s, n, tdi, tdo in groups if s in (3, 4)])
        if final != sample["final"]:
            raise ValueError(f"Unexpected final TAP state in {sample['name']}")
