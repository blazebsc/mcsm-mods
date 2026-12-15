#!/usr/bin/env python3
"""Convert a Minecraft Java skin (64x64 PNG) into a TTMod skin mod.

Reads Jesse's Male A texture from your own game archives, maps the
Java skin's torso/arms/legs onto the matching regions of Jesse's
texture atlas, rebuilds the eight archives that carry the skin, and
writes a ready-to-use TTMod mod folder (manifest.json + files/).

Usage:
    python convert_java_skin.py MY_SKIN.png "PATH\\TO\\Minecraft - Story Mode"
    python convert_java_skin.py MY_SKIN.png GAME_DIR --out ./skin-import --name "My Skin"

Requirements: Python 3.10+ standard library only (the .ttarch2
reader/writer is vendored next to this script: mcsm-sdk, MIT).

Head/face/hair are mapped too (UV-derived table below): base layer
for skin/eyes/mouth, overlay layer for hair. Known limits: A/B/base appearances supported;
mouth variants beyond the shipped sets keep Jesse's painting.
"""
import argparse
import base64
import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "mcsm-sdk"))
from mcsm import Archive  # noqa: E402  (vendored, MIT)

# target -> (texture entry, head-map constant name, portrait label)
# Head maps are per-sex (meshes differ); body jobs are shared.
TARGETS = {
    "male-a": ("skM1_jesseMaleA.d3dtx", "male", "bottom-middle portrait (Male A)"),
    "male-b": ("skM1_jesseMaleB.d3dtx", "male", "bottom-right portrait (Male B)"),
    "male-base": ("skM1_jesseMale.d3dtx", "male", "bottom-left portrait (Male base)"),
    "female-a": ("skM1_jesseFemaleA.d3dtx", "female", "top-middle portrait (Female A)"),
    "female-b": ("skM1_jesseFemaleB.d3dtx", "female", "top-right portrait (Female B)"),
    "female-base": ("skM1_jesseFemale.d3dtx", "female", "top-left portrait (Female base)"),
}


def pixel_offset(tex: bytes) -> int:
    """Pixel data starts at u32@4 + 92 in every Jesse skin texture
    (MaleA 270, FemaleA 272, MaleB 266 — verified per texture)."""
    return struct.unpack_from("<I", tex, 4)[0] + 92
ATLAS = 128
FILL = (101, 96, 92)  # semantic RGB of the atlas background filler

# The eight archives that carry the skin (base + patch sets).
# Swapping only the base copy silently does nothing: patch archives
# shadow it. All eight must serve the converted texture.
ARCHIVES = [
    "MCSM_pc_Menu_txmesh.ttarch2",
    "MCSM_pc_PC_P_Menu_compressed.ttarch2",
    "MCSM_pc_PC_103_Menu_compressed.ttarch2",
    "MCSM_pc_PC_104_Menu_compressed.ttarch2",
    "MCSM_pc_PC_105_Menu_compressed.ttarch2",
    "MCSM_pc_PC_106_Menu_compressed.ttarch2",
    "MCSM_pc_PC_107_Menu_compressed.ttarch2",
    "MCSM_pc_PC_D102_Menu_compressed.ttarch2",
]

# Head/face pixel map derived 2026-12-15 from the UVs of
# skM1_jesseMale_{head,eyes,mouthDefault,brows,hair}.d3dmesh (via a
# TelltaleToolKit dump): each entry is atlas_pixel_index, java_x, java_y
# (4 bytes, <HBB). Head base layer for head/eyes/mouth/brows, overlay
# layer (second head box at x+32) for hair. Male meshes only.
HEAD_MAP_B64 = (
    "TCAoCE0gKQhOICoITyArCFAgLAhRICwIUiAtCMIgMADDIDEAxCAyAMUgMwDGIDQAxyA0AMggNQDJ"
    "IDYAyiA3AMwgKAnNICkJziAqCc8gKwnQICwJ0SAsCdIgLQnTIC4J1CAvCdYgKADXICgB2CAoAtkg"
    "KAPaICgE2yAoBdwgKAbdICgHQiEwAUMhMQFEITIBRSEzAUYhMwFHITQBSCE1AUkhNgFKITcBTCEo"
    "Ck0hKQpPISsKUyEuClQhLwpWISkAVyEpAVghKQJZISkDWiEpBFshKQVcISkGXSEpB4QhFwOFIRcE"
    "hiEXBYchFwaIIRcHiSEYD4ohGA6LIRgNjCEYDI0hGAuOIRgKjyEYCZAhGAiRIQ8AkiEOAJMhDQCU"
    "IQwAlSELAJYhCgCXIQkAmCEIAMIhMALDITECxCEyAsUhMwLGITQCxyE0AsghNQLJITYCyiE3Aswh"
    "KAvUIS8L1iEqANchKgHYISoC2SEqA9ohKgTbISoF3CEqBt0hKgfeISoHBCIWAwUiFgQGIhYFByIW"
    "BggiFgcJIhkPCiIZDgsiGQ0MIhkMDSIZCw4iGQoPIhkJECIZCBEiDwESIg4BEyINARQiDAEVIgsB"
    "FiIKARciCQEYIggBQiIwA0MiMQNEIjIDRSIzA0YiMwNHIjQDSCI1A0kiNgNKIjcDTCIoDE0iKQxO"
    "IioMTyIrDFAiLAxRIiwMUiItDFMiLgxUIi8LViIrAFciKwFYIisCWSIrA1oiKwRbIisFXCIrBl0i"
    "KwdeIisHhCIVA4UiFQSGIhUFhyIVBogiFQeJIhoPiiIaDosiGg2MIhoMjSIaC44iGgqPIhoJkCIa"
    "CJEiDwKSIg4CkyINApQiDAKVIgsCliIKApciCQKYIggCnSIODZ4iCgmfIgsJoCIMCaEiDQmiIgkN"
    "wiIwBMMiMQTEIjIExSIzBMYiMwTHIjQEyCI1BMkiNgTKIjcEzCIoDM0iKQzOIioMzyIrDNAiLAzR"
    "IiwM0iItDNMiLgzUIi8M1iIrANciKwHYIisC2SIrA9oiKwTbIisF3CIrBt0iKwfeIisHBCMUAwUj"
    "FAQGIxQFByMUBggjFAcJIxsPCiMbDgsjGw0MIxsMDSMbCw4jGwoPIxsJECMbCBEjDwMSIw4DEyMN"
    "AxQjDAMVIwsDFiMKAxcjCQMYIwgDHiMNDR8jDA0gIwsNISMKDUIjMAVDIzEFRCMyBUUjMwVGIzMF"
    "RyM0BUgjNQVJIzYFSiM3BUwjKA1NIykNTiMqDU8jKw1QIysNUSMsDVIjLQ1TIy4NVCMvDVYjLABX"
    "IywBWCMsAlkjLANaIywEWyMsBVwjLAZdIywHXiMsB4QjEwOFIxMEhiMTBYcjEwaIIxMHiSMcD4oj"
    "HA6LIxwNjCMcDI0jHAuOIxwKjyMcCZAjHAiRIw8EkiMOBJMjDQSUIwwElSMLBJYjCgSXIwkEmCMI"
    "BJ4jDQ6fIwwOoCMLDqEjCg7CIzAGwyMxBsQjMgbFIzMGxiMzBscjNAbIIzUGySM2BsojNwbMIygO"
    "zSMpDs4jKg7PIysO0CMrDtEjLA7SIy0O0yMuDtQjLw7WIy0A1yMtAdgjLQLZIy0D2iMtBNsjLQXc"
    "Iy0G3SMtB94jLQcEJBIDBSQSBAYkEgUHJBIGCCQSBwkkHQ8KJB0OCyQdDQwkHQwNJB0LDiQdCg8k"
    "HQkQJB0IESQPBRIkDgUTJA0FFCQMBRUkCwUWJAoFFyQJBRgkCAUeJAoNHyQLDSAkDA0hJA0NQiQw"
    "B0MkMQdEJDIHRSQzB0YkMwdHJDQHSCQ1B0kkNgdKJDcHTCQoD00kKQ9OJCoPTyQrD1AkKw9RJCwP"
    "UiQtD1MkLg9UJC8PViQuAFckLgFYJC4CWSQuA1okLgRbJC4FXCQuBl0kLgdeJC4HhCQRA4UkEQSG"
    "JBEFhyQRBogkEQeJJB4PiiQeDoskHg2MJB4MjSQeC44kHgqPJB4JkCQeCJEkDwaSJA4GkyQNBpQk"
    "DAaVJAsGliQKBpckCQaYJAgG1iQvANckLwHYJC8C2SQvA9okLwTbJC8F3CQvBt0kLwfeJC8HBCUQ"
    "AwUlEAQGJRAFByUQBgglEAcJJR8PCiUfDgslHw0MJR8MDSUfCw4lHwoPJR8JECUfCBElDwcSJQ4H"
    "EyUNBxQlDAcVJQsHFiUKBxclCQcYJQgHRSUwCEYlMQhHJTIISCUzCEklNAhKJTUISyU2CEwlNwhP"
    "JToIUCU7CFElOwhSJTwIUyU9CFQlPghVJT8IViUgCFclIQhYJSIIWSUjCFolJAhbJSUIXCUmCF0l"
    "JwiJJQAIiiUBCIslAgiMJQMIjSUECI4lBQiPJQYIkCUHCJElCAiSJQkIkyUKCJQlCwiVJQwIliUN"
    "CJclDgiYJQ8ImSUQCJolEQibJRIInCUTCJ0lFAieJRUInyUWCKAlFwilJQkLqCUNC8UlMAnGJTEJ"
    "xyUyCcglMwnJJTQJyiU1CcslNgnMJTcJzSU4Cc4lOQnPJToJ0CU7CdElOwnSJTwJ0yU9CdQlPgnV"
    "JT8J1iUgCdclIQnYJSIJ2SUjCdolJAnbJSUJ3CUmCd0lJwkJJgAJCiYBCQsmAgkMJgMJDSYECQ4m"
    "BQkPJgYJECYHCREmCAkSJgkJEyYKCRQmCwkVJgwJFiYNCRcmDgkYJg8JGSYQCRomEQkbJhIJHCYT"
    "CR0mFAkeJhUJHyYWCSAmFwlFJjAKRiYxCkcmMgpIJjMKSSY0CkomNQpLJjYKTCY3Ck0mOApOJjkK"
    "TyYnC1AmMAtRJjsKUiY8ClMmPQpUJj4KVSY/ClYmIApXJiEKWCYiClkmIwpaJiQKWyYlClwmJgpd"
    "JicKiSYACoomAQqLJgIKjCYDCo0mBAqOJgUKjyYGCpAmBwqRJggKlCYLCpUmDAqYJg8KmSYQCpom"
    "EQqbJhIKnCYTCp0mFAqeJhUKnyYWCqAmFwqmJgsOpyYMDsUmMAvGJjELxyYyC8gmMwvJJjQLyiY1"
    "C8smNgvMJjcLzSY4C84mOQvPJicL0CYwDNEmJwrSJjwL0yY9C9QmPgvVJj8L1iYgC9cmIQvYJiIL"
    "2SYjC9omJAvbJiUL3CYmC90mJwsJJwALCicBCwsnAgsMJwMLDScECw4nBQsPJwYLECcHCxEnCAsU"
    "JwsLFScMCxgnDwsZJxALGicRCxsnEgscJxMLHScUCx4nFQsfJxYLICcXC0UnMAtIJzMMSSc0C0on"
    "NQtLJzYLTCc3C00nOAtOJzkLTyc6C1AnOwtRJycKUic4DFMnPQxUJz4MVSc/DFYnIAxXJyEMWCci"
    "DFknIwxaJyQMXScnDIQnDQ6JJwAMiicBDIsnAgyMJwMMjScEDI4nBQyPJwYMkCcHDJEnCAySJwkM"
    "kycKDJQnCwyVJwwMlicNDJcnDgyYJw8MmScQDJonEQybJxIMnCcTDJ0nFAyeJxUMnycWDKAnFwyl"
    "Jw4OpicMDqcnCw6oJwkOyCczDMknNAzKJzUMyyc2DMwnNwzNJzgMzic5DM8nMArQJzAK0Sc8DNIn"
    "PwzTJz0M1Cc+DNUnPwzWJyAM1ychDNgnIgzZJyMM2ickDAIoCgkEKAsOCSgADQooAQ0LKAINDCgD"
    "DQ0oBA0OKA0NDygODRAoDw0RKAgNEigJDRMoCg0UKAsNFSgMDRYoDQ0XKA4NGCgPDRkoCA0aKAkN"
    "GygKDRwoEw0dKBQNHigVDR8oFg0gKBcNJigMDicoCw5IKDMNSSg0DUooNQ1LKDYNTCg3DU0oOA1O"
    "KDkNTyg6DVAoOw1RKDwNUig8DVMoPQ1UKD4NVSg/DVYoIA1XKCENWCgiDVkoIw1aKCQNgigMCYko"
    "AA6KKAEOiygCDowoAw6NKAQOjigNDo8oDg6QKA8OkSgIDpIoCQ6TKAoOlCgLDpUoDA6WKA0OlygO"
    "DpgoDw6ZKAgOmigJDpsoCg6cKBMOnSgUDp4oFQ6fKBYOoCgXDqYoCw6nKAwOyCgzDskoNA7KKDUO"
    "yyg2DswoNw7NKDgOzig5Ds8oOg7QKDsO0Sg8DtIoPA7TKD0O1Cg+DtUoPw7WKCAO1yghDtgoIg7Z"
    "KCMO2igkDgIpDQkJKQAPCikBDwspAg8MKQMPDSkEDw4pDQ8PKQ4PECkPDxEpCA8SKQkPEykKDxQp"
    "Cw8VKQwPFikNDxcpDg8YKQ8PGSkIDxopCQ8bKQoPHCkTDx0pFA8eKRUPHykWDyApFw8mKQsJJykM"
    "CUopNQ9LKTYPTCk3D00pOA9OKTkPTyk6D1ApOw9RKTwPUik8D1MpPQ9UKT4PVSk/D1YpIA9XKSEP"
    "WCkiD5EpCAiSKQkIkykKCJQpCwiVKQwIlikNCJcpDgiYKQ8IESoICRIqCQkTKgoJFCoLCRUqDAkW"
    "Kg0JFyoOCRgqDwmBKg0IgioKD4MqCAqEKg8KkSoICpIqCQqTKgoKlCoLCpUqDAqWKg0KlyoOCpgq"
    "DwoBKw4IAisJDwMrCAoEKw8KESsICRIrCQkTKwoJFCsLCRUrDAkWKw0JFysOCRgrDwmRKwgKkisJ"
    "CpMrCgqUKwsKlSsMCpYrDQqXKw4KmCsPCg=="
)

FEMALE_HEAD_MAP_B64 = (
    "TB84CE0fOQhOHzoITx87CFAfPAhRHz0IUh8/CFMfLgdUHy8HVR8vB2wfKAdtHykHbh8qB28fKwdw"
    "HywHcR8tB3IfLgfMHzgJzR83CM4fNgjPHzUI0B80CNEfNAjSHzMI0x8yCNQfMQjVHzAI7B8oBu0f"
    "KQbuHyoG7x8rBvAfLAbxHy0G8h8uBkwgOApNIDkKTiA6Ck8gOwpQIDwKUSA+ClIgPwpUIC8FVSAv"
    "BWwgKAVtICkFbiAqBW8gKwVwICwFcSAtBXIgLgXMIDgKzSA5Cs4gOgrPIDsK0CA8CtEgPgrSID8K"
    "1CAvBdUgLwXsICgE7SApBO4gKgTvICsE8CAsBPEgLQTyIC4ETCE4C00hOQtOIToLTyE7C1AhPAtR"
    "IT4LUiE/C1QhLwRVIS8EVyENClghDgpbIQkKXCEKCmwhKANtISkDbiEqA28hKwNwISwDcSEtA3Ih"
    "LgOEIRcDhSEXBIYhFwWHIRcGiCEXB4khGA+KIRgOiyEYDYwhGAyNIRgLjiEYCo8hGAmQIRgIkSEP"
    "AJIhDgCTIQ0AlCEMAJUhCwCWIQoAlyEJAJghCADMITgLzSE5DM4hOgzPITsM0CE8DNEhPgzSIT8M"
    "1CEvA9UhLwPsISgC7SEpAu4hKgLvISsC8CEsAvEhLQLyIS4CBCIWAwUiFgQGIhYFByIWBggiFgcJ"
    "IhkPCiIZDgsiGQ0MIhkMDSIZCw4iGQoPIhkJECIZCBEiDwESIg4BEyINARQiDAEVIgsBFiIKARci"
    "CQEYIggBTCI4DE0iOQxOIjoMTyI7DFAiPAxRIj4MUiI/DFQiLwJVIi8CbCIoAm0iKQJuIioCbyIr"
    "AnAiLAJxIi0CciIuAoQiFQOFIhUEhiIVBYciFQaIIhUHiSIaD4oiGg6LIhoNjCIaDI0iGguOIhoK"
    "jyIaCZAiGgiRIg8CkiIOApMiDQKUIgwClSILApYiCgKXIgkCmCIIApwiDg2dIg4PniIKCZ8iCwmg"
    "IgwJoSINCaIiCQ+jIgkNpCIOD6UiCgmmIgsJpyIMCagiDQmpIgkPqiIJDswiOA3NIjkNziI6Dc8i"
    "Ow3QIjwN0SI+DdIiPw3UIi8B1SIvAewiKAHtIikB7iIqAe8iKwHwIiwB8SItAfIiLgEEIxQDBSMU"
    "BAYjFAUHIxQGCCMUBwkjGw8KIxsOCyMbDQwjGwwNIxsLDiMbCg8jGwkQIxsIESMPAxIjDgMTIw0D"
    "FCMMAxUjCwMWIwoDFyMJAxgjCAMeIw0PHyMMDyAjCw8hIwoPJSMNDyYjDA8nIwsPKCMKD0wjOA1N"
    "IzkNTiM6DU8jOw1QIzwNUSM+DVIjPw1TIy4AVCMvAFUjLwBsIygAbSMpAG4jKgBvIysAcCMsAHEj"
    "LQCEIxMDhSMTBIYjEwWHIxMGiCMTB4kjHA+KIxwOiyMcDYwjHAyNIxwLjiMcCo8jHAmQIxwIkSMP"
    "BJIjDgSTIw0ElCMMBJUjCwSWIwoElyMJBJgjCASeIw0OnyMMDqAjCw6hIwoOpSMNDqYjDA6nIwsO"
    "qCMKDswjOA7NIzkOziM6Ds8jOw7QIzwO0SM+DtIjPw7TIy4A1CMvANUjLwAEJBIDBSQSBAYkEgUH"
    "JBIGCCQSBwkkHQ8KJB0OCyQdDQwkHQwNJB0LDiQdCg8kHQkQJB0IESQPBRIkDgUTJA0FFCQMBRUk"
    "CwUWJAoFFyQJBRgkCAUeJAoPHyQLDyAkDA8hJA0PJSQKDyYkCw8nJAwPKCQND0wkOA9NJDkPTiQ6"
    "D08kOw9QJDwPUSQ+D1IkPw+EJBEDhSQRBIYkEQWHJBEGiCQRB4kkHg+KJB4OiyQeDYwkHgyNJB4L"
    "jiQeCo8kHgmQJB4IkSQPBpIkDgaTJA0GlCQMBpUkCwaWJAoGlyQJBpgkCAbOJDoPzyQ7D9AkPA/R"
    "JD4PBCUQAwUlEAQGJRAFByUQBgglEAcJJR8PCiUfDgslHw0MJR8MDSUfCw4lHwoPJR8JECUfCBEl"
    "DwcSJQ4HEyUNBxQlDAcVJQsHFiUKBxclCQcYJQgHiSUACIolAQiLJQIIjCUDCI0lBAiOJQUIjyUG"
    "CJAlBwiRJQgIkiUJCJMlCgiUJQsIlSUMCJYlDQiXJQ4ImCUPCJklEAiaJREImyUSCJwlEwidJRQI"
    "niUVCJ8lFgigJRcIpSUJC6glDQvHJSgIyCUpCMslIAjMJSEIzSUiCM4lIwjPJSQI0CUwCNElMQjS"
    "JTII0yUzCNQlNAjVJTQI1iU1CNclNgjYJTcI2SUsCNolLQjbJS4I3CUvCN0lLwgJJgAJCiYBCQsm"
    "AgkMJgMJDSYECQ4mBQkPJgYJECYHCREmCAkSJgkJEyYKCRQmCwkVJgwJFiYNCRcmDgkYJg8JGSYQ"
    "CRomEQkbJhIJHCYTCR0mFAkeJhUJHyYWCSAmFwlHJigJSCYpCUsmIAlMJiEJTSYiCU4mIwlPJiQJ"
    "UCYwCVEmMQlSJjIJUyYzCVQmNAlVJjQJViY1CVcmNglYJjcJWSYsCVomLQlbJi4JXCYvCV0mLwlp"
    "JioIaiYrCGsmLAhsJi0IbSYuCG4mLwiCJggOgyYJDoQmCw6FJg8OhiYIDokmAAqKJgEKiyYCCowm"
    "AwqNJgQKjiYFCo8mBgqQJgcKkSYICpQmCwqVJgwKmCYPCpkmEAqaJhEKmyYSCpwmEwqdJhQKniYV"
    "Cp8mFgqgJhcKpSYKDqYmCg6nJg0OqCYNDscmKArIJikKyyYgCswmIQrNJiIKziYjCs8mJArQJjAK"
    "0SYxCtImMgrTJjMK1CY0CtUmNArWJjUK1yY2CtgmNwrcJi8K3SYvCukmKgjqJisI7iYvCAInDQ8D"
    "JwsOBCcIDgUnDw8GJwgPCScACwonAQsLJwILDCcDCw0nBAsOJwULDycGCxAnBwsRJwgLFCcLCxUn"
    "DAsYJw8LGScQCxonEQsbJxILHCcTCx0nFAseJxULHycWCyAnFwslJwwOJicMDicnCw4oJwsORyco"
    "CkgnKQpLJyAKTCchCk0nIgpOJyMKTyckClAnMApRJzEKUicyClMnMwpUJzQKVSc0ClYnNQpXJzYK"
    "WCc3ClwnLwpdJy8KgicKD4MnCg6EJwoIhScND4YnCg6JJwAMiicBDIsnAgyMJwMMjScEDI4nBQyP"
    "JwYMkCcHDJEnCAySJwkMkycKDJQnCwyVJwwMlicNDJcnDgyYJw8MmScQDJonEQybJxIMnCcTDJ0n"
    "FAyeJxUMnycWDKAnFwylJw4PpicMD6cnCw+oJwkPyycgC8wnIQvNJyILzicjC88nJAvQJyQL0Scx"
    "C9InMgvTJzML1Cc0C9UnNAvWJzUL1yc2C9gnNwsCKAsPAygLDgQoCwgFKAwPBigMDgkoAA0KKAEN"
    "CygCDQwoAw0NKAQNDigNDQ8oDg0QKA8NESgIDRIoCQ0TKAoNFCgLDRUoDA0WKA0NFygODRgoDw0Z"
    "KAgNGigJDRsoCg0cKBMNHSgUDR4oFQ0fKBYNICgXDSYoDA4nKAsOSyggDEwoIQtNKCILTigjC08o"
    "JAtQKCQLUSgxC1IoMgtTKDMLVCg0C1UoNAtWKDULVyg2C1goNwuCKAwPgygMDoQoDAiFKAsPhigN"
    "DokoAA6KKAEOiygCDowoAw6NKAQOjigNDo8oDg6QKA8OkSgIDpIoCQ6TKAoOlCgLDpUoDA6WKA0O"
    "lygODpgoDw6ZKAgOmigJDpsoCg6cKBMOnSgUDp4oFQ6fKBYOoCgXDqYoCw+nKAwPyyggDMwoIQzN"
    "KCIMzigjDM8oJAzQKCQM0SgxDNIoMgzTKDMM1Cg0DNUoNAzWKDUM1yg2DNgoNwwCKQ0PAykNDgQp"
    "DQgFKQoPCSkADwopAQ8LKQIPDCkDDw0pBA8OKQ0PDykODxApDw8RKQgPEikJDxMpCg8UKQsPFSkM"
    "DxYpDQ8XKQ4PGCkPDxkpCA8aKQkPGykKDxwpEw8dKRQPHikVDx8pFg8gKRcPJikLCScpDAlLKSAN"
    "TCkhDU0pIg1OKSMNTykkDVApJA1RKTENUikyDVMpMw1UKTQNVSk0DVYpNQ1XKTYNWCk3DYQpCweR"
    "KQgIkikJEJMpChCUKQsQlSkMEJYpDRCXKQ4QmCkPCMspIA3MKSENzSkiDc4pIw3PKSQN0CkkDdEp"
    "JQ3SKTIN0ykzDdQpNA3VKTQN1ik1DdcpNg3YKTcNDCoIEA4qDhAQKggIESoPEBIqCQgTKgoIFCoL"
    "CBUqDAgWKg0IFyoOCBgqCBAZKg8ISyogDkwqIQ5NKiIOVio1DlcqNg5YKjcOgSoJCIIqCwiMKggQ"
    "jSoPCI4qDhCPKggIkCoICZEqDhCSKgkJkyoKCZQqCwmVKgwJlioNCZcqDgmYKgkQmSoPCcsqIA/X"
    "KjYP2Co3DwErCQgCKwwIDCsIEA0rDwkOKw4QDysICRArCAoRKwgJEisOEBMrDRAUKwwQFSsLEBYr"
    "ChAXKwkQGCsPCRkrDwqBKwoIgisICowrCRCNKw8KjisPEI8rCAqRKwgKkisJCpMrCgqUKwsKlSsM"
    "CpYrDQqXKw4KmCsPCqArCwyhKwwMDCwJEA0sCw4OLA8QICwLDCEsDAyMLAkQjiwPEA=="
)

# Body pixel maps derived 2026-12-15 from the UVs of
# skM1_jesse{Male,Female}_{torso,armLeft,armRight,legs,handLeftDefault,
# handRightDefault}.d3dmesh (same rasterizer as the head maps):
# atlas pixel -> Java texel by 3D position within each part's box,
# faces classified by dominant normal. Replaces the old rectangle-fit
# body jobs (which misplaced asymmetric layers like skirts/sleeves).
BODY_MAP_B64 = (
    "syAgNbQgITW1ICI1tiAiNbcgIzW4ICQ1uSAmNbogJzW7ICg1vCApNb0gKjW+ICs1MyEgODQhITg1"
    "ISI4NiEiODchIzg4ISQ4OSEmODohJzg7ISg4PCEpOD0hKjg+ISs4syEgO7QhITu1ISI7tiEiO7ch"
    "Izu4ISQ7uSEmO7ohJzu7ISg7vCEpO70hKju+ISs7MyIgPjQiIT41IiI+NiIiPjciIz44IiQ+OSIm"
    "PjoiJz47Iig+PCIpPj0iKj4+Iis+uCIoMLkiKjC6IiswOCMoMTkjKjE6IysxuCMoMrkjKTK6Iysy"
    "OCQoMzkkKTM6JCszryQwELAkMRCxJDMQuCQvPrkkLj66JCw+LyUwETAlMRExJTMROCUvOzklLjs6"
    "JSw7ryUwErAlMhKxJTMSuCUvOLklLji6JSw4LyYwEzAmMhMxJjMTOCYvNTkmLjU6Jiw1ryY3HrAm"
    "NR6xJjQeuCYnMLkmJjC6JiQwLyc3GzAnNRsxJzQbOCcnMTknJjE6JyQxryc3GLAnNRixJzQYuCcn"
    "MrknJjK6JyQyLyg3FTAoNRUxKDQVOCgnMzkoJTM6KCQzrygvELAoLRCxKCwQLykvETApLRExKSwR"
    "rykvErApLhKxKSwSLyovEzAqLhMxKiwTqyooFawqKRWtKioVriorFa8qLBWwKi0VsSovFbIqMBWz"
    "KjEVtCoxFbUqMhW2KjMVKysoGCwrKRgtKyoYLisrGC8rLBgwKy0YMSsvGDIrMBgzKzEYNCsxGDUr"
    "Mhg2KzMYqysoG6wrKRutKyobrisrG68rLBuwKy0bsSsvG7IrMBuzKzEbtCsxG7UrMhu2KzMbuyso"
    "NbwrKTW9Kyo1visrNSssKB4sLCkeLSwqHi4sKx4vLCweMCwtHjEsLx4yLDAeMywxHjQsMR41LDIe"
    "NiwzHjssKDg8LCk4PSwqOD4sKzi7LCg7vCwpO70sKju+LCs7Oy0oPjwtKT49LSo+Pi0rPqUtKxWm"
    "LSsYpy0rG6gtKx6vLSw+sC0sO7EtLDiyLSw1sy0kMLQtJDG1LSQyti0kM7ctJzW4LSc4uS0nO7ot"
    "Jz67LSswvC0rMb0tKzK+LSszJS4qFSYuKhgnLiobKC4qHi8uLD4wLiw7MS4sODIuLDUzLiQwNC4k"
    "MTUuJDI2LiQzNy4nNTguJzg5Lic7Oi4nPjsuKzA8LisxPS4rMj4uKzOlLikVpi4pGKcuKRuoLike"
    "ry4tPrAuLTuxLi04si4tNbMuJTC0LiUxtS4lMrYuJTO3LiY1uC4mOLkuJju6LiY+uy4qMLwuKjG9"
    "Lioyvi4qMyUvKBUmLygYJy8oGygvKB4vLy0+MC8tOzEvLTgyLy01My8lMDQvJTE1LyUyNi8lMzcv"
    "JjU4LyY4OS8mOzovJj47LyowPC8qMT0vKjI+LyozmS8wE5ovMBKbLzARnC8wEJ0vLB6eLywbny8s"
    "GKAvLBWhLy8Toi8vEqMvLxGkLy8QpS83FaYvNxinLzcbqC83Hq8vLT6wLy07sS8tOLIvLTWzLyUw"
    "tC8lMbUvJTK2LyUzty8mNbgvJji5LyY7ui8mPrsvKjC8LyoxvS8qMr4vKjMZMDATGjAwEhswMBEc"
    "MDAQHTAsHh4wLBsfMCwYIDAsFSEwLxMiMC8SIzAvESQwLxAlMDcVJjA3GCcwNxsoMDceLzAuPjAw"
    "LjsxMC44MjAuNTMwJjA0MCYxNTAmMjYwJjM3MCU1ODAlODkwJTs6MCU+OzApMDwwKTE9MCkyPjAp"
    "M5kwMROaMDESmzAxEZwwMRCdMC0enjAtG58wLRigMC0VoTAuE6IwLhKjMC4RpDAuEKUwNhWmMDYY"
    "pzA2G6gwNh6vMC4+sDAuO7EwLjiyMC41szAmMLQwJjG1MCYytjAmM7cwJTW4MCU4uTAlO7owJT67"
    "MCkwvDApMb0wKTK+MCkzGTExExoxMRIbMTERHDExEB0xLR4eMS0bHzEtGCAxLRUhMS4TIjEuEiMx"
    "LhEkMS4QJTE2FSYxNhgnMTYbKDE2Hi8xLz4wMS87MTEvODIxLzUzMScwNDEnMTUxJzI2MSczNzEk"
    "NTgxJDg5MSQ7OjEkPjsxKDA8MSgxPTEoMj4xKDOZMTETmjExEpsxMRGcMTEQnTEtHp4xLRufMS0Y"
    "oDEtFaExLhOiMS4SozEuEaQxLhClMTYVpjE2GKcxNhuoMTYerzEvPrAxLzuxMS84sjEvNbMxJzC0"
    "MScxtTEnMrYxJzO3MSQ1uDEkOLkxJDu6MSQ+uzEoMLwxKDG9MSgyvjEoMxkyMhMaMjISGzIyERwy"
    "MhAdMi4eHjIuGx8yLhggMi4VITItEyIyLRIjMi0RJDItECUyNRUmMjUYJzI1GygyNR47MiM+PDIi"
    "Pj0yIT4+MiA+mTIyE5oyMhKbMjIRnDIyEJ0yLh6eMi4bnzIuGKAyLhWhMi0TojItEqMyLRGkMi0Q"
    "pTI1FaYyNRinMjUbqDI1HrsyIzu8MiI7vTIhO74yIDsZMzMTGjMzEhszMxEcMzMQHTMvHh4zLxsf"
    "My8YIDMvFSEzLBMiMywSIzMsESQzLBAlMzQVJjM0GCczNBsoMzQeKjMHEyszBxIsMwcRLTMHEDMz"
    "FzA0MxYwNTMVMDYzFDA7MyM4PDMiOD0zITg+MyA4mTMzE5ozMxKbMzMRnDMzEJ0zLx6eMy8bnzMv"
    "GKAzLxWhMywTojMsEqMzLBGkMywQpTM0FaYzNBinMzQbqDM0HqozBhOrMwYSrDMGEa0zBhCzMxcx"
    "tDMWMbUzFTG2MxQxuzMjNbwzIjW9MyE1vjMgNRk0Mx4aNDIeGzQxHhw0MB4qNAUTKzQFEiw0BREt"
    "NAUQMzQXMjQ0FjI1NBUyNjQUMpk0MxuaNDIbmzQxG5w0MBuqNAQTqzQEEqw0BBGtNAQQszQXM7Q0"
    "FjO1NBUztjQUMxk1MxgaNTIYGzUxGBw1MBgeNQwUHzUNFCA1DhQhNQ8UIjUAFCM1ARQkNQIUJTUD"
    "FCY1BBQnNQUUKDUGFCk1BxQqNQgUKzUJFCw1ChQtNQsULzUQNDA1ETQxNRI0MjUTNDM1FDQ0NRU0"
    "NTUWNDY1FzQ3NRg0ODUZNDk1GjQ6NRs0OzUcNDw1HTQ9NR40PjUfNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUzFZo1MhWbNTEVnDUwFZ41DBSfNQ0UoDUOFKE1DxSiNQAUozUBFKQ1"
    "AhSlNQMUpjUEFKc1BRSoNQYUqTUHFKo1CBSrNQkUrDUKFK01CxSvNRA0sDURNLE1EjSyNRM0szUU"
    "NLQ1FTS1NRY0tjUXNLc1GDS4NRk0uTUaNLo1GzS7NRw0vDUdNL01HjS+NR80BTYbEQY2GhEHNhkR"
    "CDYYEQk2FxEKNhYRCzYVEQw2FBEeNgwUHzYNFCA2DhQhNg8UIjYAFCM2ARQkNgIUJTYDFCY2BBQn"
    "NgUUKDYGFCk2BxQqNggUKzYJFCw2ChQtNgsULzYQNDA2ETQxNhI0MjYTNDM2FDQ0NhU0NTYWNDY2"
    "FzQ3Nhg0ODYZNDk2GjQ6Nhs0OzYcNDw2HTQ9Nh40PjYfNIU2GxKGNhoShzYZEog2GBKJNhcSijYW"
    "Eos2FRKMNhQSnjYMFJ82DRSgNg4UoTYPFKI2ABSjNgEUpDYCFKU2AxSmNgQUpzYFFKg2BhSpNgcU"
    "qjYIFKs2CRSsNgoUrTYLFK82EDSwNhE0sTYSNLI2EzSzNhQ0tDYVNLU2FjS2Nhc0tzYYNLg2GTS5"
    "Nho0ujYbNLs2HDS8Nh00vTYeNL42HzQFNxsTBjcaEwc3GRMINxgTCTcXEwo3FhMLNxUTDDcUEx43"
    "DBQfNw0UIDcOFCE3DxQiNwAUIzcBFCQ3AhQlNwMUJjcEFCc3BRQoNwYUKTcHFCo3CBQrNwkULDcK"
    "FC03CxQvNxA0MDcRNDE3EjQyNxM0MzcUNDQ3FTQ1NxY0NjcXNDc3GDQ4Nxk0OTcaNDo3GzQ7Nxw0"
    "PDcdND03HjQ+Nx80gTcQFII3ERSDNxIUhDcTFIU3FBSGNxUUhzcWFIg3FxSJNxgUijcZFIs3GhSM"
    "NxsUjTccFI43HRSPNx4UkDcfFJE3IBSSNyEUkzciFJQ3IxSVNyQUljclFJc3JhSYNycUnjcMFZ83"
    "DRWgNw4VoTcPFaI3ABWjNwEVpDcCFaU3AxWmNwQVpzcFFag3BhWpNwcVqjcIFas3CRWsNwoVrTcL"
    "Fa83EDWwNxE1sTcSNbI3EzWzNxQ1tDcVNbU3FjW2Nxc1tzcYNbg3GTW5Nxo1ujcbNbs3HDW8Nx01"
    "vTceNb43HzUBOBAVAjgRFQM4EhUEOBMVBTgUFQY4FRUHOBYVCDgXFQk4GBUKOBkVCzgaFQw4GxUN"
    "OBwVDjgdFQ84HhUQOB8VETggFRI4IRUTOCIVFDgjFRU4JBUWOCUVFzgmFRg4JxUeOAwWHzgNFiA4"
    "DhYhOA8WIjgAFiM4ARYkOAIWJTgDFiY4BBYnOAUWKDgGFik4BxYqOAgWKzgJFiw4ChYtOAsWLzgQ"
    "NjA4ETYxOBI2MjgTNjM4FDY0OBU2NTgWNjY4FzY3OBg2ODgZNjk4GjY6OBs2OzgcNjw4HTY9OB42"
    "PjgfNoE4EBaCOBEWgzgSFoQ4ExaFOBQWhjgVFoc4FhaIOBcWiTgYFoo4GRaLOBoWjDgbFo04HBaO"
    "OB0WjzgeFpA4HxaROCAWkjghFpM4IhaUOCMWlTgkFpY4JRaXOCYWmDgnFp44DBefOA0XoDgOF6E4"
    "DxeiOAAXozgBF6Q4AhelOAMXpjgEF6c4BReoOAYXqTgHF6o4CBerOAkXrDgKF604CxevOBA3sDgR"
    "N7E4EjeyOBM3szgUN7Q4FTe1OBY3tjgXN7c4GDe4OBk3uTgaN7o4Gze7OBw3vDgdN704Hje+OB83"
    "ATkQFwI5ERcDORIXBDkTFwU5FBcGORUXBzkWFwg5FxcJORgXCjkZFws5GhcMORsXDTkcFw45HRcP"
    "OR4XEDkfFxE5IBcSOSEXEzkiFxQ5IxcVOSQXFjklFxc5JhcYOScXHjkMGB85DRggOQ4YITkPGCI5"
    "ABgjOQEYJDkCGCU5AxgmOQQYJzkFGCg5BhgpOQcYKjkIGCs5CRgsOQoYLTkLGC85EDgwORE4MTkS"
    "ODI5EzgzORQ4NDkVODU5Fjg2ORc4NzkYODg5GTg5ORo4OjkbODs5HDg8OR04PTkeOD45HziBORAY"
    "gjkRGIM5EhiEORMYhTkUGIY5FRiHORYYiDkXGIk5GBiKORkYizkaGIw5GxiNORwYjjkdGI85HhiQ"
    "OR8YkTkgGJI5IRiTOSIYlDkjGJU5JBiWOSUYlzkmGJg5JxieOQwanzkNGqA5DhqhOQ8aojkAGqM5"
    "ARqkOQIapTkDGqY5BBqnOQUaqDkGGqk5BxqqOQgaqzkJGqw5ChqtOQsarzkQOrA5ETqxORI6sjkT"
    "OrM5FDq0ORU6tTkWOrY5Fzq3ORg6uDkZOrk5Gjq6ORs6uzkcOrw5HTq9OR46vjkfOgE6EBkCOhEZ"
    "AzoSGQQ6ExkFOhQZBjoVGQc6FhkIOhcZCToYGQo6GRkLOhoZDDobGQ06HBkOOh0ZDzoeGRA6HxkR"
    "OiAZEjohGRM6IhkUOiMZFTokGRY6JRkXOiYZGDonGR46DBsfOg0bIDoOGyE6DxsiOgAbIzoBGyQ6"
    "AhslOgMbJjoEGyc6BRsoOgYbKToHGyo6CBsrOgkbLDoKGy06CxsvOhA7MDoROzE6EjsyOhM7MzoU"
    "OzQ6FTs1OhY7NjoXOzc6GDs4Ohk7OToaOzo6Gzs7Ohw7PDodOz06Hjs+Oh87gToQGoI6ERqDOhIa"
    "hDoTGoU6FBqGOhUahzoWGog6FxqJOhgaijoZGos6GhqMOhsajTocGo46HRqPOh4akDofGpE6IBqS"
    "OiEakzoiGpQ6IxqVOiQaljolGpc6JhqYOicanjoMG586DRugOg4boToPG6I6ABujOgEbpDoCG6U6"
    "AxumOgQbpzoFG6g6BhupOgcbqjoIG6s6CRusOgobrToLG686EDuwOhE7sToSO7I6EzuzOhQ7tDoV"
    "O7U6Fju2Ohc7tzoYO7g6GTu5Oho7ujobO7s6HDu8Oh07vToeO746HzsBOxAbAjsRGwM7EhsEOxMb"
    "BTsUGwY7FRsHOxYbCDsXGwk7GBsKOxkbCzsaGww7GxsNOxwbDjsdGw87HhsQOx8bETsgGxI7IRsT"
    "OyIbFDsjGxU7JBsWOyUbFzsmGxg7JxseOwwcHzsNHCA7DhwhOw8cIjsAHCM7ARwkOwIcJTsDHCY7"
    "BBwnOwUcKDsGHCk7BxwqOwgcKzsJHCw7ChwtOwscLzsQPDA7ETwxOxI8MjsTPDM7FDw0OxU8NTsW"
    "PDY7Fzw3Oxg8ODsZPDk7Gjw6Oxs8OzscPDw7HTw9Ox48PjsfPIE7EByCOxEcgzsSHIQ7ExyFOxQc"
    "hjsVHIc7FhyIOxcciTsYHIo7GRyLOxocjDsbHI07HByOOx0cjzseHJA7HxyROyAckjshHJM7IhyU"
    "OyMclTskHJY7JRyXOyYcmDsnHJ47DB2fOw0doDsOHaE7Dx2iOwAdozsBHaQ7Ah2lOwMdpjsEHac7"
    "BR2oOwYdqTsHHao7CB2rOwkdrDsKHa07Cx2vOxA9sDsRPbE7Ej2yOxM9szsUPbQ7FT21OxY9tjsX"
    "Pbc7GD24Oxk9uTsaPbo7Gz27Oxw9vDsdPb07Hj2+Ox89ATwQHQI8ER0DPBIdBDwTHQU8FB0GPBUd"
    "BzwWHQg8Fx0JPBgdCjwZHQs8Gh0MPBsdDTwcHQ48HR0PPB4dEDwfHRE8IB0SPCEdEzwiHRQ8Ix0V"
    "PCQdFjwlHRc8Jh0YPCcdHjwEEB88BRAgPAYQITwHECI8BxAjPAcRJDwHEiU8BxMmPAcTJzwGEyg8"
    "BRMpPAQTKjwEEys8BBIsPAQRLTwEEC88FzAwPBcxMTwXMjI8FzMzPBczNDwWMzU8FTM2PBQzNzwU"
    "Mzg8FDI5PBQxOjwUMDs8FDA8PBUwPTwWMD48FzCBPBAegjwRHoM8Eh6EPBMehTwUHoY8FR6HPBYe"
    "iDwXHok8GB6KPBkeizwaHow8Gx6NPBwejjwdHo88Hh6QPB8ekTwgHpI8IR6TPCIelDwjHpU8JB6W"
    "PCUelzwmHpg8Jx6ePAwenzwNHqA8Dh6hPA8eojwAHqM8AR6kPAIepTwDHqY8BB6nPAUeqDwGHqk8"
    "Bx6qPAgeqzwJHqw8Ch6tPAserzwQPrA8ET6xPBI+sjwTPrM8FD60PBU+tTwWPrY8Fz63PBg+uDwZ"
    "Prk8Gj66PBs+uzwcPrw8HT69PB4+vjwfPgE9EB8CPREfAz0SHwQ9Ex8FPRQfBj0VHwc9Fh8IPRcf"
    "CT0YHwo9GR8LPRofDD0bHw09HB8OPR0fDz0eHxA9Hx8RPSAfEj0hHxM9Ih8UPSMfFT0kHxY9JR8X"
    "PSYfGD0nHx49DB8fPQ0fID0OHyE9Dx8iPQAfIz0BHyQ9Ah8lPQMfJj0EHyc9BR8oPQYfKT0HHyo9"
    "CB8rPQkfLD0KHy09Cx8vPRA/MD0RPzE9Ej8yPRM/Mz0UPzQ9FT81PRY/Nj0XPzc9GD84PRk/OT0a"
    "Pzo9Gz87PRw/PD0dPz09Hj8+PR8/hT0cEIY9HRCHPR4QiD0fEIk9IBCKPSEQiz0iEIw9IxCmPQgQ"
    "pz0JEKg9ChCpPQsQsz0YMLQ9GTC1PRowtj0bMAU+HBEGPh0RBz4eEQg+HxEJPiARCj4hEQs+IhEM"
    "PiMRJj4IESc+CREoPgoRKT4LETM+GDE0PhkxNT4aMTY+GzGFPhwShj4dEoc+HhKIPh8SiT4gEoo+"
    "IRKLPiISjD4jEqY+CBKnPgkSqD4KEqk+CxKzPhgytD4ZMrU+GjK2PhsyBT8cEwY/HRMHPx4TCD8f"
    "Ewk/IBMKPyETCz8iEww/IxMmPwgTJz8JEyg/ChMpPwsTMz8YMzQ/GTM1PxozNj8bMw=="
)

FEMALE_BODY_MAP_B64 = (
    "syAgNbQgITW1ICI1tiAiNbcgIzW4ICQ1uSAmNbogJzW7ICg1vCApNb0gKjW+ICs1MyEgODQhITg1"
    "ISI4NiEiODchIzg4ISQ4OSEmODohJzg7ISg4PCEpOD0hKjg+ISs4syEgO7QhITu1ISI7tiEiO7ch"
    "Izu4ISQ7uSEmO7ohJzu7ISg7vCEpO70hKju+ISs7MyIgPjQiIT41IiI+NiIiPjciIz44IiQ+OSIm"
    "PjoiJz47Iig+PCIpPj0iKj4+Iis+uCIoMLkiKjC6IiswOCMoMTkjKjE6IysxuCMoMrkjKTK6Iysy"
    "OCQoMzkkKTM6JCszryQwELAkMRCxJDMQuCQvPrkkLj66JCw+LyUwETAlMRExJTMROCUvOzklLjs6"
    "JSw7ryUwErAlMhKxJTMSuCUvOLklLji6JSw4LyYwEzAmMhMxJjMTOCYvNTkmLjU6Jiw1ryY3HrAm"
    "NR6xJjQeuCYnMLkmJjC6JiQwLyc3GzAnNRsxJzQbOCcnMTknJjE6JyQxryc3GLAnNRixJzQYuCcn"
    "MrknJjK6JyQyLyg3FTAoNRUxKDQVOCgnMzkoJTM6KCQzrygvELAoLRCxKCwQLykvETApLRExKSwR"
    "rykvErApLhKxKSwSLyovEzAqLhMxKiwTqyooFawqKRWtKioVriorFa8qLBWwKi0VsSovFbIqMBWz"
    "KjEVtCoxFbUqMhW2KjMVKysoGCwrKRgtKyoYLisrGC8rLBgwKy0YMSsvGDIrMBgzKzEYNCsxGDUr"
    "Mhg2KzMYqysoG6wrKRutKyobrisrG68rLBuwKy0bsSsvG7IrMBuzKzEbtCsxG7UrMhu2KzMbuyso"
    "NbwrKTW9Kyo1visrNSssKB4sLCkeLSwqHi4sKx4vLCweMCwtHjEsLx4yLDAeMywxHjQsMR41LDIe"
    "NiwzHjssKDg8LCk4PSwqOD4sKzi7LCg7vCwpO70sKju+LCs7Oy0oPjwtKT49LSo+Pi0rPqUtKxam"
    "LSsYpy0rG6gtKx2vLSw+sC0sO7EtLDiyLSw1sy0kMLQtJDG1LSQyti0kM7ctJzW4LSc4uS0nO7ot"
    "Jz67LSswvC0rMb0tKzK+LSszJS4qFiYuKhgnLiobKC4qHS8uLD4wLiw7MS4sODIuLDUzLiQwNC4k"
    "MTUuJDI2LiQzNy4nNTguJzg5Lic7Oi4nPjsuKzA8LisxPS4rMj4uKzOlLikWpi4pGKcuKRuoLikd"
    "ry4tPrAuLTuxLi04si4tNbMuJTC0LiUxtS4lMrYuJTO3LiY1uC4mOLkuJju6LiY+uy4qMLwuKjG9"
    "Lioyvi4qMyUvKBYmLygYJy8oGygvKB0vLy0+MC8tOzEvLTgyLy01My8lMDQvJTE1LyUyNi8lMzcv"
    "JjU4LyY4OS8mOzovJj47LyowPC8qMT0vKjI+LyozmS8wE5ovMBKbLzARnC8wEJ0vLB2eLywbny8s"
    "GKAvLBahLy8Toi8vEqMvLxGkLy8QpS83FqYvNxinLzcbqC83Ha8vLj6wLy47sS8uOLIvLjWzLyYw"
    "tC8mMbUvJjK2LyYzty8lNbgvJTi5LyU7ui8lPrsvKTC8LykxvS8pMr4vKTMZMDATGjAwEhswMBEc"
    "MDAQHTAsHR4wLBsfMCwYIDAsFiEwLxMiMC8SIzAvESQwLxAlMDcWJjA3GCcwNxsoMDcdLzAuPjAw"
    "LjsxMC44MjAuNTMwJjA0MCYxNTAmMjYwJjM3MCU1ODAlODkwJTs6MCU+OzApMDwwKTE9MCkyPjAp"
    "M5kwMROaMDESmzAxEZwwMRCdMC0dnjAtG58wLRigMC0WoTAuE6IwLhKjMC4RpDAuEKUwNhamMDYY"
    "pzA2G6gwNh2vMC8+sDAvO7EwLziyMC81szAnMLQwJzG1MCcytjAnM7cwJDW4MCQ4uTAkO7owJD67"
    "MCgwvDAoMb0wKDK+MCgzGTExExoxMRIbMTERHDExEB0xLR4eMS0bHzEtGCAxLRUhMS4TIjEuEiMx"
    "LhEkMS4QJTE2FSYxNhgnMTYbKDE2Hi8xLz4wMS87MTEvODIxLzUzMScwNDEnMTUxJzI2MSczNzEk"
    "NTgxJDg5MSQ7OjEkPjsxKDA8MSgxPTEoMj4xKDOZMTITmjEyEpsxMhGcMTIQnTEuHp4xLhufMS4Y"
    "oDEuFaExLROiMS0SozEtEaQxLRClMTUVpjE1GKcxNRuoMTUerzEvPrAxLzuxMS84sjEvNbMxJzC0"
    "MScxtTEnMrYxJzO3MSQ1uDEkOLkxJDu6MSQ+uzEoMLwxKDG9MSgyvjEoMxkyMhMaMjISGzIyERwy"
    "MhAdMi4eHjIuGx8yLhggMi4VITItEyIyLRIjMi0RJDItECUyNRUmMjUYJzI1GygyNR47MiM+PDIi"
    "Pj0yIT4+MiA+mTIzE5oyMxKbMjMRnDIzEJ0yLx6eMi8bnzIvGKAyLxWhMiwTojIsEqMyLBGkMiwQ"
    "pTI0FaYyNBinMjQbqDI0HrsyIzu8MiI7vTIhO74yIDsZMzMTGjMzEhszMxEcMzMQHTMvHh4zLxsf"
    "My8YIDMvFSEzLBMiMywSIzMsESQzLBAlMzQVJjM0GCczNBsoMzQeKjMHEyszBxIsMwcRLTMHEDMz"
    "FzA0MxYwNTMVMDYzFDA7MyM4PDMiOD0zITg+MyA4mTMzE5ozMxKbMzMRnDMzEJ0zLx6eMy8bnzMv"
    "GKAzLxWhMywTojMsEqMzLBGkMywQpTM0FaYzNBinMzQbqDM0HqozBhOrMwYSrDMGEa0zBhCzMxcx"
    "tDMWMbUzFTG2MxQxuzMjNbwzIjW9MyE1vjMgNRk0Mx4aNDIeGzQxHhw0MB4qNAUTKzQFEiw0BREt"
    "NAUQMzQXMjQ0FjI1NBUyNjQUMpk0MxuaNDIbmzQxG5w0MBuqNAQTqzQEEqw0BBGtNAQQszQXM7Q0"
    "FjO1NBUztjQUMxk1MxgaNTIYGzUxGBw1MBgeNQwUHzUNFCA1DhQhNQ8UIjUAFCM1ARQkNQIUJTUD"
    "FCY1BBQnNQUUKDUGFCk1BxQqNQgUKzUJFCw1ChQtNQsULzUQNDA1ETQxNRI0MjUTNDM1FDQ0NRU0"
    "NTUWNDY1FzQ3NRg0ODUZNDk1GjQ6NRs0OzUcNDw1HTQ9NR40PjUfNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUzFZo1MhWbNTEVnDUwFZ41DBSfNQ0UoDUOFKE1DxSiNQAUozUBFKQ1"
    "AhSlNQMUpjUEFKc1BRSoNQYUqTUHFKo1CBSrNQkUrDUKFK01CxSvNRA0sDURNLE1EjSyNRM0szUU"
    "NLQ1FTS1NRY0tjUXNLc1GDS4NRk0uTUaNLo1GzS7NRw0vDUdNL01HjS+NR80BTYbEQY2GhEHNhkR"
    "CDYYEQk2FxEKNhYRCzYVEQw2FBEeNgwUHzYNFCA2DhQhNg8UIjYAFCM2ARQkNgIUJTYDFCY2BBQn"
    "NgUUKDYGFCk2BxQqNggUKzYJFCw2ChQtNgsULzYQNDA2ETQxNhI0MjYTNDM2FDQ0NhU0NTYWNDY2"
    "FzQ3Nhg0ODYZNDk2GjQ6Nhs0OzYcNDw2HTQ9Nh40PjYfNIU2GxKGNhoShzYZEog2GBKJNhcSijYW"
    "Eos2FRKMNhQSnjYMFJ82DRSgNg4UoTYPFKI2ABSjNgEUpDYCFKU2AxSmNgQUpzYFFKg2BhSpNgcU"
    "qjYIFKs2CRSsNgoUrTYLFK82EDSwNhE0sTYSNLI2EzSzNhQ0tDYVNLU2FjS2Nhc0tzYYNLg2GTS5"
    "Nho0ujYbNLs2HDS8Nh00vTYeNL42HzQFNxsTBjcaEwc3GRMINxgTCTcXEwo3FhMLNxUTDDcUEx43"
    "DBQfNw0UIDcOFCE3DxQiNwAUIzcBFCQ3AhQlNwMUJjcEFCc3BRQoNwYUKTcHFCo3CBQrNwkULDcK"
    "FC03CxQvNxA0MDcRNDE3EjQyNxM0MzcUNDQ3FTQ1NxY0NjcXNDc3GDQ4Nxk0OTcaNDo3GzQ7Nxw0"
    "PDcdND03HjQ+Nx80gTcQFII3ERSDNxIUhDcTFIU3FBSGNxUUhzcWFIg3FxSJNxgUijcZFIs3GhSM"
    "NxsUjTccFI43HRSPNx4UkDcfFJE3IBSSNyEUkzciFJQ3IxSVNyQUljclFJc3JhSYNycUnjcMFZ83"
    "DRWgNw4VoTcPFaI3ABWjNwEVpDcCFaU3AxWmNwQVpzcFFag3BhWpNwcVqjcIFas3CRWsNwoVrTcL"
    "Fa83EDWwNxE1sTcSNbI3EzWzNxQ1tDcVNbU3FjW2Nxc1tzcYNbg3GTW5Nxo1ujcbNbs3HDW8Nx01"
    "vTceNb43HzUBOBAVAjgRFQM4EhUEOBMVBTgUFQY4FRUHOBYVCDgXFQk4GBUKOBkVCzgaFQw4GxUN"
    "OBwVDjgdFQ84HhUQOB8VETggFRI4IRUTOCIVFDgjFRU4JBUWOCUVFzgmFRg4JxUeOAwWHzgNFiA4"
    "DhYhOA8WIjgAFiM4ARYkOAIWJTgDFiY4BBYnOAUWKDgGFik4BxYqOAgWKzgJFiw4ChYtOAsWLzgQ"
    "NjA4ETYxOBI2MjgTNjM4FDY0OBU2NTgWNjY4FzY3OBg2ODgZNjk4GjY6OBs2OzgcNjw4HTY9OB42"
    "PjgfNoE4EBaCOBEWgzgSFoQ4ExaFOBQWhjgVFoc4FhaIOBcWiTgYFoo4GRaLOBoWjDgbFo04HBaO"
    "OB0WjzgeFpA4HxaROCAWkjghFpM4IhaUOCMWlTgkFpY4JRaXOCYWmDgnFp44DBefOA0XoDgOF6E4"
    "DxeiOAAXozgBF6Q4AhelOAMXpjgEF6c4BReoOAYXqTgHF6o4CBerOAkXrDgKF604CxevOBA3sDgR"
    "N7E4EjeyOBM3szgUN7Q4FTe1OBY3tjgXN7c4GDe4OBk3uTgaN7o4Gze7OBw3vDgdN704Hje+OB83"
    "ATkQFwI5ERcDORIXBDkTFwU5FBcGORUXBzkWFwg5FxcJORgXCjkZFws5GhcMORsXDTkcFw45HRcP"
    "OR4XEDkfFxE5IBcSOSEXEzkiFxQ5IxcVOSQXFjklFxc5JhcYOScXHjkMGB85DRggOQ4YITkPGCI5"
    "ABgjOQEYJDkCGCU5AxgmOQQYJzkFGCg5BhgpOQcYKjkIGCs5CRgsOQoYLTkLGC85EDgwORE4MTkS"
    "ODI5EzgzORQ4NDkVODU5Fjg2ORc4NzkYODg5GTg5ORo4OjkbODs5HDg8OR04PTkeOD45HziBORAY"
    "gjkRGIM5EhiEORMYhTkUGIY5FRiHORYYiDkXGIk5GBiKORkYizkaGIw5GxiNORwYjjkdGI85HhiQ"
    "OR8YkTkgGJI5IRiTOSIYlDkjGJU5JBiWOSUYlzkmGJg5JxieOQwanzkNGqA5DhqhOQ8aojkAGqM5"
    "ARqkOQIapTkDGqY5BBqnOQUaqDkGGqk5BxqqOQgaqzkJGqw5ChqtOQsarzkQOrA5ETqxORI6sjkT"
    "OrM5FDq0ORU6tTkWOrY5Fzq3ORg6uDkZOrk5Gjq6ORs6uzkcOrw5HTq9OR46vjkfOgE6EBkCOhEZ"
    "AzoSGQQ6ExkFOhQZBjoVGQc6FhkIOhcZCToYGQo6GRkLOhoZDDobGQ06HBkOOh0ZDzoeGRA6HxkR"
    "OiAZEjohGRM6IhkUOiMZFTokGRY6JRkXOiYZGDonGR46DBsfOg0bIDoOGyE6DxsiOgAbIzoBGyQ6"
    "AhslOgMbJjoEGyc6BRsoOgYbKToHGyo6CBsrOgkbLDoKGy06CxsvOhA7MDoROzE6EjsyOhM7MzoU"
    "OzQ6FTs1OhY7NjoXOzc6GDs4Ohk7OToaOzo6Gzs7Ohw7PDodOz06Hjs+Oh87gToQGoI6ERqDOhIa"
    "hDoTGoU6FBqGOhUahzoWGog6FxqJOhgaijoZGos6GhqMOhsajTocGo46HRqPOh4akDofGpE6IBqS"
    "OiEakzoiGpQ6IxqVOiQaljolGpc6JhqYOicanjoMG586DRugOg4boToPG6I6ABujOgEbpDoCG6U6"
    "AxumOgQbpzoFG6g6BhupOgcbqjoIG6s6CRusOgobrToLG686EDuwOhE7sToSO7I6EzuzOhQ7tDoV"
    "O7U6Fju2Ohc7tzoYO7g6GTu5Oho7ujobO7s6HDu8Oh07vToeO746HzsBOxAbAjsRGwM7EhsEOxMb"
    "BTsUGwY7FRsHOxYbCDsXGwk7GBsKOxkbCzsaGww7GxsNOxwbDjsdGw87HhsQOx8bETsgGxI7IRsT"
    "OyIbFDsjGxU7JBsWOyUbFzsmGxg7JxseOwwcHzsNHCA7DhwhOw8cIjsAHCM7ARwkOwIcJTsDHCY7"
    "BBwnOwUcKDsGHCk7BxwqOwgcKzsJHCw7ChwtOwscLzsQPDA7ETwxOxI8MjsTPDM7FDw0OxU8NTsW"
    "PDY7Fzw3Oxg8ODsZPDk7Gjw6Oxs8OzscPDw7HTw9Ox48PjsfPIE7EByCOxEcgzsSHIQ7ExyFOxQc"
    "hjsVHIc7FhyIOxcciTsYHIo7GRyLOxocjDsbHI07HByOOx0cjzseHJA7HxyROyAckjshHJM7IhyU"
    "OyMclTskHJY7JRyXOyYcmDsnHJ47DB2fOw0doDsOHaE7Dx2iOwAdozsBHaQ7Ah2lOwMdpjsEHac7"
    "BR2oOwYdqTsHHao7CB2rOwkdrDsKHa07Cx2vOxA9sDsRPbE7Ej2yOxM9szsUPbQ7FT21OxY9tjsX"
    "Pbc7GD24Oxk9uTsaPbo7Gz27Oxw9vDsdPb07Hj2+Ox89ATwQHQI8ER0DPBIdBDwTHQU8FB0GPBUd"
    "BzwWHQg8Fx0JPBgdCjwZHQs8Gh0MPBsdDTwcHQ48HR0PPB4dEDwfHRE8IB0SPCEdEzwiHRQ8Ix0V"
    "PCQdFjwlHRc8Jh0YPCcdHjwEEB88BRAgPAYQITwHECI8BxAjPAcRJDwHEiU8BxMmPAcTJzwGEyg8"
    "BRMpPAQTKjwEEys8BBIsPAQRLTwEEC88FzAwPBcxMTwXMjI8FzMzPBczNDwWMzU8FTM2PBQzNzwU"
    "Mzg8FDI5PBQxOjwUMDs8FDA8PBUwPTwWMD48FzCBPBAegjwRHoM8Eh6EPBMehTwUHoY8FR6HPBYe"
    "iDwXHok8GB6KPBkeizwaHow8Gx6NPBwejjwdHo88Hh6QPB8ekTwgHpI8IR6TPCIelDwjHpU8JB6W"
    "PCUelzwmHpg8Jx6ePAwenzwNHqA8Dh6hPA8eojwAHqM8AR6kPAIepTwDHqY8BB6nPAUeqDwGHqk8"
    "Bx6qPAgeqzwJHqw8Ch6tPAserzwQPrA8ET6xPBI+sjwTPrM8FD60PBU+tTwWPrY8Fz63PBg+uDwZ"
    "Prk8Gj66PBs+uzwcPrw8HT69PB4+vjwfPgE9EB8CPREfAz0SHwQ9Ex8FPRQfBj0VHwc9Fh8IPRcf"
    "CT0YHwo9GR8LPRofDD0bHw09HB8OPR0fDz0eHxA9Hx8RPSAfEj0hHxM9Ih8UPSMfFT0kHxY9JR8X"
    "PSYfGD0nHx49DB8fPQ0fID0OHyE9Dx8iPQAfIz0BHyQ9Ah8lPQMfJj0EHyc9BR8oPQYfKT0HHyo9"
    "CB8rPQkfLD0KHy09Cx8vPRA/MD0RPzE9Ej8yPRM/Mz0UPzQ9FT81PRY/Nj0XPzc9GD84PRk/OT0a"
    "Pzo9Gz87PRw/PD0dPz09Hj8+PR8/hT0cEIY9HRCHPR4QiD0fEIk9IBCKPSEQiz0iEIw9IxCmPQgQ"
    "pz0JEKg9ChCpPQsQsz0YMLQ9GTC1PRowtj0bMAU+EB8GPhAfBz4QHwg+EB8JPhAfCj4QHws+EB8M"
    "PhAfJj4IESc+CREoPgoRKT4LETM+GDE0PhkxNT4aMTY+GzGFPhwShj4dEoc+HhKIPh8SiT4gEoo+"
    "IRKLPiISjD4jEqY+CBKnPgkSqD4KEqk+CxKzPhgytD4ZMrU+GjK2PhsyBT8cEwY/HRMHPx4TCD8f"
    "Ewk/IBMKPyETCz8iEww/IxMmPwgTJz8JEyg/ChMpPwsTMz8YMzQ/GTM1PxozNj8bMw=="
)

# ---------------------------------------------------------------- PNG decode
def read_png_rgba(path: Path) -> tuple[bytes, int, int]:
    """Decode an 8/16-bit PNG to RGBA bytes. No interlace support."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"error: {path} is not a PNG file")
    pos = 8
    idat = bytearray()
    plte = []
    trns = None
    w = h = depth = ctype = interlace = None
    while pos < len(data):
        if pos + 8 > len(data):
            break
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            w, h, depth, ctype, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"PLTE":
            plte = [tuple(chunk[i:i + 3]) for i in range(0, len(chunk), 3)]
        elif kind == b"tRNS":
            trns = chunk
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
        pos += 12 + length
    if interlace:
        raise SystemExit("error: interlaced PNG not supported - re-export the skin "
                         "(most skin sites/editors can save non-interlaced PNG)")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None or depth not in (8, 16):
        raise SystemExit(f"error: unsupported PNG (color type {ctype}, bit depth {depth})")
    raw = zlib.decompress(bytes(idat))
    bdepth = depth // 8
    stride = w * channels * bdepth
    bpp = channels * bdepth
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        filt = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if filt == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f"error: bad PNG filter {filt}")
        prev = line
        for x in range(w):
            o = (y * w + x)
            s = x * channels * bdepth
            d = o * 4
            if ctype == 6:      # RGBA
                out[d:d + 4] = (line[s], line[s + bdepth], line[s + 2 * bdepth], line[s + 3 * bdepth])
            elif ctype == 2:    # RGB
                out[d:d + 3] = (line[s], line[s + bdepth], line[s + 2 * bdepth])
                out[d + 3] = 255
            elif ctype == 4:    # gray+alpha
                g = line[s]
                out[d:d + 3] = (g, g, g)
                out[d + 3] = line[s + bdepth]
            elif ctype == 0:    # gray
                g = line[s]
                out[d:d + 3] = (g, g, g)
                out[d + 3] = 255
            elif ctype == 3:    # palette
                idx = line[s]
                r, g, b = plte[idx]
                out[d:d + 3] = (r, g, b)
                out[d + 3] = trns[idx] if trns and idx < len(trns) else 255
    return bytes(out), w, h


# ---------------------------------------------------------------- conversion
def semantic_pixels(tex: bytes) -> list[tuple[int, int, int]]:
    """BGRA bytes -> semantic RGB tuples (original alpha kept aside)."""
    off = pixel_offset(tex)
    px = tex[off:off + ATLAS * ATLAS * 4]
    return [(px[i + 2], px[i + 1], px[i]) for i in range(0, len(px), 4)]


def convert(tex: bytes, skin: bytes, sw: int, head_map_b64: str, sex: str) -> bytes:
    sem = semantic_pixels(tex)

    out = list(sem)
    # body via UV pixel map (torso/arms/legs/hands)
    raw_body = base64.b64decode(BODY_MAP_B64 if sex == "male" else FEMALE_BODY_MAP_B64)
    for i in range(0, len(raw_body), 4):
        atlas_idx, jx, jy = struct.unpack_from("<HBB", raw_body, i)
        si = (jy * sw + jx) * 4
        if skin[si + 3] >= 128:
            out[atlas_idx] = (skin[si], skin[si + 1], skin[si + 2])

    # head/face/hair via the UV-derived pixel map
    raw = base64.b64decode(head_map_b64)
    for i in range(0, len(raw), 4):
        atlas_idx, jx, jy = struct.unpack_from("<HBB", raw, i)
        si = (jy * sw + jx) * 4
        if skin[si + 3] >= 128:
            out[atlas_idx] = (skin[si], skin[si + 1], skin[si + 2])

    off = pixel_offset(tex)
    px = tex[off:off + ATLAS * ATLAS * 4]
    bgra = bytearray(len(px))
    for n, (r, g, b) in enumerate(out):
        o = n * 4
        bgra[o], bgra[o + 1], bgra[o + 2], bgra[o + 3] = b, g, r, px[o + 3]
    return tex[:off] + bytes(bgra) + tex[off + ATLAS * ATLAS * 4:]


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("skin", help="your Minecraft Java skin PNG (64x64)")
    ap.add_argument("game_dir", help="your Minecraft Story Mode game folder "
                                     "(the one containing archives/ and MinecraftStoryMode.exe)")
    ap.add_argument("--out", default=None, help="output mod folder (default: ./skin-import)")
    ap.add_argument("--name", default="My Java Skin", help="display name in the Mods menu")
    ap.add_argument("--target", default="male-a", choices=list(TARGETS),
                    help="appearance slot to replace (default: male-a)")
    ap.add_argument("--female", action="store_true",
                    help="alias for --target female-a")
    args = ap.parse_args()

    skin_path, game = Path(args.skin), Path(args.game_dir)
    skin, w, h = read_png_rgba(skin_path)
    if (w, h) != (64, 64):
        raise SystemExit(f"error: expected a 64x64 modern Java skin, got {w}x{h}. "
                         "Old 64x32 skins are not supported yet - download the 64x64 version "
                         "from your skin site.")
    archives_dir = game / "archives"
    base_archive = archives_dir / ARCHIVES[0]
    if not base_archive.exists():
        raise SystemExit(f"error: {base_archive} not found - is that the game folder?")

    if args.female:
        args.target = "female-a"
    texture, sex, portrait = TARGETS[args.target]
    head_map = FEMALE_HEAD_MAP_B64 if sex == "female" else HEAD_MAP_B64
    with Archive.open(base_archive) as a:
        template = a.read(texture)
    converted = convert(template, skin, w, head_map, sex)

    out_dir = Path(args.out) if args.out else Path("skin-import")
    files_dir = out_dir / "files" / "archives"
    files_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ARCHIVES:
        src = archives_dir / name
        if not src.exists():
            raise SystemExit(f"error: {src} missing from your game archives")
        with Archive.open(src) as a:
            settings = a.settings()
            entries = [(n, converted if n == texture else a.read(n)) for n in a.names()]
        dst = files_dir / name
        Archive.create(dst, entries, **settings)
        with Archive.open(dst) as a:
            assert a.read(texture) == converted, name
        files[f"archives/{name}"] = f"files/archives/{name}"
        print(f"  rebuilt {name}")

    manifest = {
        "id": "skin.java-import",
        "name": args.name,
        "version": "1.0.0",
        "description": f"Your Minecraft Java skin worn by Jesse ({args.target}): "
                       "body, face and hair mapped from your skin. Generated "
                       "locally from your own game files.",
        "api": 1,
        "games": ["minecraft-story-mode:s1"],
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=4) + "\n")
    print(f"\nDone: mod folder written to {out_dir.resolve()}")
    print(f"Next: move the '{out_dir.name}' folder into your game's mods/ folder, "
          f"launch the game, and pick the {portrait}.")
    print("Note: hair comes from your skin's overlay (second) layer - "
          "if your editor shows a hat/hair layer, that's the one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
