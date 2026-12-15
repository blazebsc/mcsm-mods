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
    "syAwNbQgMTW1IDI1tiAyNbcgMzW4IDQ1uSA2NbogNzW7IDg1vCA5Nb0gOjW+IDs1MyEwODQhMTg1"
    "ITI4NiEyODchMzg4ITQ4OSE2ODohNzg7ITg4PCE5OD0hOjg+ITs4syEwO7QhMTu1ITI7tiEyO7ch"
    "Mzu4ITQ7uSE2O7ohNzu7ITg7vCE5O70hOju+ITs7MyIwPjQiMT41IjI+NiIyPjciMz44IjQ+OSI2"
    "PjoiNz47Ijg+PCI5Pj0iOj4+Ijs+uCI4MLkiOjC6IjswOCM4MTkjOjE6IzsxuCM4MrkjOTK6Izsy"
    "OCQ4MzkkOTM6JDszryQwELAkMRCxJDMQuCQ/PrkkPj66JDw+LyUwETAlMRExJTMROCU/OzklPjs6"
    "JTw7ryUwErAlMhKxJTMSuCU/OLklPji6JTw4LyYwEzAmMhMxJjMTOCY/NTkmPjU6Jjw1ryY3HrAm"
    "NR6xJjQeuCY3MLkmNjC6JjQwLyc3GzAnNRsxJzQbOCc3MTknNjE6JzQxryc3GLAnNRixJzQYuCc3"
    "MrknNjK6JzQyLyg3FTAoNRUxKDQVOCg3MzkoNTM6KDQzrygvELAoLRCxKCwQLykvETApLRExKSwR"
    "rykvErApLhKxKSwSLyovEzAqLhMxKiwTqyooFawqKRWtKioVriorFa8qLBWwKi0VsSovFbIqMBWz"
    "KjEVtCoxFbUqMhW2KjMVKysoGCwrKRgtKyoYLisrGC8rLBgwKy0YMSsvGDIrMBgzKzEYNCsxGDUr"
    "Mhg2KzMYqysoG6wrKRutKyobrisrG68rLBuwKy0bsSsvG7IrMBuzKzEbtCsxG7UrMhu2KzMbuys4"
    "NbwrOTW9Kzo1vis7NSssKB4sLCkeLSwqHi4sKx4vLCweMCwtHjEsLx4yLDAeMywxHjQsMR41LDIe"
    "NiwzHjssODg8LDk4PSw6OD4sOzi7LDg7vCw5O70sOju+LDs7Oy04PjwtOT49LTo+Pi07PqUtKxWm"
    "LSsYpy0rG6gtKx6vLTw+sC08O7EtPDiyLTw1sy00MLQtNDG1LTQyti00M7ctNzW4LTc4uS03O7ot"
    "Nz67LTswvC07Mb0tOzK+LTszJS4qFSYuKhgnLiobKC4qHi8uPD4wLjw7MS48ODIuPDUzLjQwNC40"
    "MTUuNDI2LjQzNy43NTguNzg5Ljc7Oi43PjsuOzA8LjsxPS47Mj4uOzOlLikVpi4pGKcuKRuoLike"
    "ry49PrAuPTuxLj04si49NbMuNTC0LjUxtS41MrYuNTO3LjY1uC42OLkuNju6LjY+uy46MLwuOjG9"
    "Ljoyvi46MyUvKBUmLygYJy8oGygvKB4vLz0+MC89OzEvPTgyLz01My81MDQvNTE1LzUyNi81Mzcv"
    "NjU4LzY4OS82OzovNj47LzowPC86MT0vOjI+LzozmS8wE5ovMBKbLzARnC8wEJ0vLB6eLywbny8s"
    "GKAvLBWhLy8Toi8vEqMvLxGkLy8QpS83FaYvNxinLzcbqC83Hq8vPT6wLz07sS89OLIvPTWzLzUw"
    "tC81MbUvNTK2LzUzty82NbgvNji5LzY7ui82PrsvOjC8LzoxvS86Mr4vOjMZMDATGjAwEhswMBEc"
    "MDAQHTAsHh4wLBsfMCwYIDAsFSEwLxMiMC8SIzAvESQwLxAlMDcVJjA3GCcwNxsoMDceLzA+PjAw"
    "PjsxMD44MjA+NTMwNjA0MDYxNTA2MjYwNjM3MDU1ODA1ODkwNTs6MDU+OzA5MDwwOTE9MDkyPjA5"
    "M5kwMROaMDESmzAxEZwwMRCdMC0enjAtG58wLRigMC0VoTAuE6IwLhKjMC4RpDAuEKUwNhWmMDYY"
    "pzA2G6gwNh6vMD4+sDA+O7EwPjiyMD41szA2MLQwNjG1MDYytjA2M7cwNTW4MDU4uTA1O7owNT67"
    "MDkwvDA5Mb0wOTK+MDkzGTExExoxMRIbMTERHDExEB0xLR4eMS0bHzEtGCAxLRUhMS4TIjEuEiMx"
    "LhEkMS4QJTE2FSYxNhgnMTYbKDE2Hi8xPz4wMT87MTE/ODIxPzUzMTcwNDE3MTUxNzI2MTczNzE0"
    "NTgxNDg5MTQ7OjE0PjsxODA8MTgxPTE4Mj4xODOZMTETmjExEpsxMRGcMTEQnTEtHp4xLRufMS0Y"
    "oDEtFaExLhOiMS4SozEuEaQxLhClMTYVpjE2GKcxNhuoMTYerzE/PrAxPzuxMT84sjE/NbMxNzC0"
    "MTcxtTE3MrYxNzO3MTQ1uDE0OLkxNDu6MTQ+uzE4MLwxODG9MTgyvjE4MxkyMhMaMjISGzIyERwy"
    "MhAdMi4eHjIuGx8yLhggMi4VITItEyIyLRIjMi0RJDItECUyNRUmMjUYJzI1GygyNR47MjM+PDIy"
    "Pj0yMT4+MjA+mTIyE5oyMhKbMjIRnDIyEJ0yLh6eMi4bnzIuGKAyLhWhMi0TojItEqMyLRGkMi0Q"
    "pTI1FaYyNRinMjUbqDI1HrsyMzu8MjI7vTIxO74yMDsZMzMTGjMzEhszMxEcMzMQHTMvHh4zLxsf"
    "My8YIDMvFSEzLBMiMywSIzMsESQzLBAlMzQVJjM0GCczNBsoMzQeKjMXMyszFzIsMxcxLTMXMDMz"
    "JzA0MyYwNTMlMDYzJDA7MzM4PDMyOD0zMTg+MzA4mTMzE5ozMxKbMzMRnDMzEJ0zLx6eMy8bnzMv"
    "GKAzLxWhMywTojMsEqMzLBGkMywQpTM0FaYzNBinMzQbqDM0HqozFjOrMxYyrDMWMa0zFjCzMycx"
    "tDMmMbUzJTG2MyQxuzMzNbwzMjW9MzE1vjMwNRk0Mx4aNDIeGzQxHhw0MB4qNBUzKzQVMiw0FTEt"
    "NBUwMzQnMjQ0JjI1NCUyNjQkMpk0MxuaNDIbmzQxG5w0MBuqNBQzqzQUMqw0FDGtNBQwszQnM7Q0"
    "JjO1NCUztjQkMxk1MxgaNTIYGzUxGBw1MBgeNRw0HzUdNCA1HjQhNR80IjUQNCM1ETQkNRI0JTUT"
    "NCY1FDQnNRU0KDUWNCk1FzQqNRg0KzUZNCw1GjQtNRs0LzUgNDA1ITQxNSI0MjUjNDM1JDQ0NSU0"
    "NTUmNDY1JzQ3NSg0ODUpNDk1KjQ6NSs0OzUsNDw1LTQ9NS40PjUvNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUzFZo1MhWbNTEVnDUwFZ41HDSfNR00oDUeNKE1HzSiNRA0ozURNKQ1"
    "EjSlNRM0pjUUNKc1FTSoNRY0qTUXNKo1GDSrNRk0rDUaNK01GzSvNSA0sDUhNLE1IjSyNSM0szUk"
    "NLQ1JTS1NSY0tjUnNLc1KDS4NSk0uTUqNLo1KzS7NSw0vDUtNL01LjS+NS80BTYbEQY2GhEHNhkR"
    "CDYYEQk2FxEKNhYRCzYVEQw2FBEeNhw0HzYdNCA2HjQhNh80IjYQNCM2ETQkNhI0JTYTNCY2FDQn"
    "NhU0KDYWNCk2FzQqNhg0KzYZNCw2GjQtNhs0LzYgNDA2ITQxNiI0MjYjNDM2JDQ0NiU0NTYmNDY2"
    "JzQ3Nig0ODYpNDk2KjQ6Nis0OzYsNDw2LTQ9Ni40PjYvNIU2GxKGNhoShzYZEog2GBKJNhcSijYW"
    "Eos2FRKMNhQSnjYcNJ82HTSgNh40oTYfNKI2EDSjNhE0pDYSNKU2EzSmNhQ0pzYVNKg2FjSpNhc0"
    "qjYYNKs2GTSsNho0rTYbNK82IDSwNiE0sTYiNLI2IzSzNiQ0tDYlNLU2JjS2Nic0tzYoNLg2KTS5"
    "Nio0ujYrNLs2LDS8Ni00vTYuNL42LzQFNxsTBjcaEwc3GRMINxgTCTcXEwo3FhMLNxUTDDcUEx43"
    "HDQfNx00IDceNCE3HzQiNxA0IzcRNCQ3EjQlNxM0JjcUNCc3FTQoNxY0KTcXNCo3GDQrNxk0LDca"
    "NC03GzQvNyA0MDchNDE3IjQyNyM0MzckNDQ3JTQ1NyY0NjcnNDc3KDQ4Nyk0OTcqNDo3KzQ7Nyw0"
    "PDctND03LjQ+Ny80gTcQFII3ERSDNxIUhDcTFIU3FBSGNxUUhzcWFIg3FxSJNxgUijcZFIs3GhSM"
    "NxsUjTccFI43HRSPNx4UkDcfFJE3IBSSNyEUkzciFJQ3IxSVNyQUljclFJc3JhSYNycUnjccNZ83"
    "HTWgNx41oTcfNaI3EDWjNxE1pDcSNaU3EzWmNxQ1pzcVNag3FjWpNxc1qjcYNas3GTWsNxo1rTcb"
    "Na83IDWwNyE1sTciNbI3IzWzNyQ1tDclNbU3JjW2Nyc1tzcoNbg3KTW5Nyo1ujcrNbs3LDW8Ny01"
    "vTcuNb43LzUBOBAVAjgRFQM4EhUEOBMVBTgUFQY4FRUHOBYVCDgXFQk4GBUKOBkVCzgaFQw4GxUN"
    "OBwVDjgdFQ84HhUQOB8VETggFRI4IRUTOCIVFDgjFRU4JBUWOCUVFzgmFRg4JxUeOBw2HzgdNiA4"
    "HjYhOB82IjgQNiM4ETYkOBI2JTgTNiY4FDYnOBU2KDgWNik4FzYqOBg2KzgZNiw4GjYtOBs2Lzgg"
    "NjA4ITYxOCI2MjgjNjM4JDY0OCU2NTgmNjY4JzY3OCg2ODgpNjk4KjY6OCs2OzgsNjw4LTY9OC42"
    "PjgvNoE4EBaCOBEWgzgSFoQ4ExaFOBQWhjgVFoc4FhaIOBcWiTgYFoo4GRaLOBoWjDgbFo04HBaO"
    "OB0WjzgeFpA4HxaROCAWkjghFpM4IhaUOCMWlTgkFpY4JRaXOCYWmDgnFp44HDefOB03oDgeN6E4"
    "HzeiOBA3ozgRN6Q4EjelOBM3pjgUN6c4FTeoOBY3qTgXN6o4GDerOBk3rDgaN604GzevOCA3sDgh"
    "N7E4IjeyOCM3szgkN7Q4JTe1OCY3tjgnN7c4KDe4OCk3uTgqN7o4Kze7OCw3vDgtN704Lje+OC83"
    "ATkQFwI5ERcDORIXBDkTFwU5FBcGORUXBzkWFwg5FxcJORgXCjkZFws5GhcMORsXDTkcFw45HRcP"
    "OR4XEDkfFxE5IBcSOSEXEzkiFxQ5IxcVOSQXFjklFxc5JhcYOScXHjkcOB85HTggOR44ITkfOCI5"
    "EDgjORE4JDkSOCU5EzgmORQ4JzkVOCg5FjgpORc4KjkYOCs5GTgsORo4LTkbOC85IDgwOSE4MTki"
    "ODI5IzgzOSQ4NDklODU5Jjg2OSc4NzkoODg5KTg5OSo4OjkrODs5LDg8OS04PTkuOD45LziBORAY"
    "gjkRGIM5EhiEORMYhTkUGIY5FRiHORYYiDkXGIk5GBiKORkYizkaGIw5GxiNORwYjjkdGI85HhiQ"
    "OR8YkTkgGJI5IRiTOSIYlDkjGJU5JBiWOSUYlzkmGJg5JxieORw6nzkdOqA5HjqhOR86ojkQOqM5"
    "ETqkORI6pTkTOqY5FDqnORU6qDkWOqk5FzqqORg6qzkZOqw5GjqtORs6rzkgOrA5ITqxOSI6sjkj"
    "OrM5JDq0OSU6tTkmOrY5Jzq3OSg6uDkpOrk5Kjq6OSs6uzksOrw5LTq9OS46vjkvOgE6EBkCOhEZ"
    "AzoSGQQ6ExkFOhQZBjoVGQc6FhkIOhcZCToYGQo6GRkLOhoZDDobGQ06HBkOOh0ZDzoeGRA6HxkR"
    "OiAZEjohGRM6IhkUOiMZFTokGRY6JRkXOiYZGDonGR46HDsfOh07IDoeOyE6HzsiOhA7IzoROyQ6"
    "EjslOhM7JjoUOyc6FTsoOhY7KToXOyo6GDsrOhk7LDoaOy06GzsvOiA7MDohOzE6IjsyOiM7Mzok"
    "OzQ6JTs1OiY7NjonOzc6KDs4Oik7OToqOzo6Kzs7Oiw7PDotOz06Ljs+Oi87gToQGoI6ERqDOhIa"
    "hDoTGoU6FBqGOhUahzoWGog6FxqJOhgaijoZGos6GhqMOhsajTocGo46HRqPOh4akDofGpE6IBqS"
    "OiEakzoiGpQ6IxqVOiQaljolGpc6JhqYOicanjocO586HTugOh47oTofO6I6EDujOhE7pDoSO6U6"
    "EzumOhQ7pzoVO6g6FjupOhc7qjoYO6s6GTusOho7rTobO686IDuwOiE7sToiO7I6IzuzOiQ7tDol"
    "O7U6Jju2Oic7tzooO7g6KTu5Oio7ujorO7s6LDu8Oi07vTouO746LzsBOxAbAjsRGwM7EhsEOxMb"
    "BTsUGwY7FRsHOxYbCDsXGwk7GBsKOxkbCzsaGww7GxsNOxwbDjsdGw87HhsQOx8bETsgGxI7IRsT"
    "OyIbFDsjGxU7JBsWOyUbFzsmGxg7JxseOxw8HzsdPCA7HjwhOx88IjsQPCM7ETwkOxI8JTsTPCY7"
    "FDwnOxU8KDsWPCk7FzwqOxg8KzsZPCw7GjwtOxs8LzsgPDA7ITwxOyI8MjsjPDM7JDw0OyU8NTsm"
    "PDY7Jzw3Oyg8ODspPDk7Kjw6Oys8OzssPDw7LTw9Oy48PjsvPIE7EByCOxEcgzsSHIQ7ExyFOxQc"
    "hjsVHIc7FhyIOxcciTsYHIo7GRyLOxocjDsbHI07HByOOx0cjzseHJA7HxyROyAckjshHJM7IhyU"
    "OyMclTskHJY7JRyXOyYcmDsnHJ47HD2fOx09oDsePaE7Hz2iOxA9ozsRPaQ7Ej2lOxM9pjsUPac7"
    "FT2oOxY9qTsXPao7GD2rOxk9rDsaPa07Gz2vOyA9sDshPbE7Ij2yOyM9szskPbQ7JT21OyY9tjsn"
    "Pbc7KD24Oyk9uTsqPbo7Kz27Oyw9vDstPb07Lj2+Oy89ATwQHQI8ER0DPBIdBDwTHQU8FB0GPBUd"
    "BzwWHQg8Fx0JPBgdCjwZHQs8Gh0MPBsdDTwcHQ48HR0PPB4dEDwfHRE8IB0SPCEdEzwiHRQ8Ix0V"
    "PCQdFjwlHRc8Jh0YPCcdHjwUMB88FTAgPBYwITwXMCI8FzAjPBcxJDwXMiU8FzMmPBczJzwWMyg8"
    "FTMpPBQzKjwUMys8FDIsPBQxLTwUMC88JzAwPCcxMTwnMjI8JzMzPCczNDwmMzU8JTM2PCQzNzwk"
    "Mzg8JDI5PCQxOjwkMDs8JDA8PCUwPTwmMD48JzCBPBAegjwRHoM8Eh6EPBMehTwUHoY8FR6HPBYe"
    "iDwXHok8GB6KPBkeizwaHow8Gx6NPBwejjwdHo88Hh6QPB8ekTwgHpI8IR6TPCIelDwjHpU8JB6W"
    "PCUelzwmHpg8Jx6ePBw+nzwdPqA8Hj6hPB8+ojwQPqM8ET6kPBI+pTwTPqY8FD6nPBU+qDwWPqk8"
    "Fz6qPBg+qzwZPqw8Gj6tPBs+rzwgPrA8IT6xPCI+sjwjPrM8JD60PCU+tTwmPrY8Jz63PCg+uDwp"
    "Prk8Kj66PCs+uzwsPrw8LT69PC4+vjwvPgE9EB8CPREfAz0SHwQ9Ex8FPRQfBj0VHwc9Fh8IPRcf"
    "CT0YHwo9GR8LPRofDD0bHw09HB8OPR0fDz0eHxA9Hx8RPSAfEj0hHxM9Ih8UPSMfFT0kHxY9JR8X"
    "PSYfGD0nHx49HD8fPR0/ID0ePyE9Hz8iPRA/Iz0RPyQ9Ej8lPRM/Jj0UPyc9FT8oPRY/KT0XPyo9"
    "GD8rPRk/LD0aPy09Gz8vPSA/MD0hPzE9Ij8yPSM/Mz0kPzQ9JT81PSY/Nj0nPzc9KD84PSk/OT0q"
    "Pzo9Kz87PSw/PD0tPz09Lj8+PS8/hT0cEIY9HRCHPR4QiD0fEIk9IBCKPSEQiz0iEIw9IxCmPRgw"
    "pz0ZMKg9GjCpPRswsz0oMLQ9KTC1PSowtj0rMAU+HBEGPh0RBz4eEQg+HxEJPiARCj4hEQs+IhEM"
    "PiMRJj4YMSc+GTEoPhoxKT4bMTM+KDE0PikxNT4qMTY+KzGFPhwShj4dEoc+HhKIPh8SiT4gEoo+"
    "IRKLPiISjD4jEqY+GDKnPhkyqD4aMqk+GzKzPigytD4pMrU+KjK2PisyBT8cEwY/HRMHPx4TCD8f"
    "Ewk/IBMKPyETCz8iEww/IxMmPxgzJz8ZMyg/GjMpPxszMz8oMzQ/KTM1PyozNj8rMw=="
)

FEMALE_BODY_MAP_B64 = (
    "syAwNbQgMTW1IDI1tiAyNbcgMzW4IDQ1uSA2NbogNzW7IDg1vCA5Nb0gOjW+IDs1MyEwODQhMTg1"
    "ITI4NiEyODchMzg4ITQ4OSE2ODohNzg7ITg4PCE5OD0hOjg+ITs4syEwO7QhMTu1ITI7tiEyO7ch"
    "Mzu4ITQ7uSE2O7ohNzu7ITg7vCE5O70hOju+ITs7MyIwPjQiMT41IjI+NiIyPjciMz44IjQ+OSI2"
    "PjoiNz47Ijg+PCI5Pj0iOj4+Ijs+uCI4MLkiOjC6IjswOCM4MTkjOjE6IzsxuCM4MrkjOTK6Izsy"
    "OCQ4MzkkOTM6JDszryQwELAkMRCxJDMQuCQ/PrkkPj66JDw+LyUwETAlMRExJTMROCU/OzklPjs6"
    "JTw7ryUwErAlMhKxJTMSuCU/OLklPji6JTw4LyYwEzAmMhMxJjMTOCY/NTkmPjU6Jjw1ryY3HrAm"
    "NR6xJjQeuCY3MLkmNjC6JjQwLyc3GzAnNRsxJzQbOCc3MTknNjE6JzQxryc3GLAnNRixJzQYuCc3"
    "MrknNjK6JzQyLyg3FTAoNRUxKDQVOCg3MzkoNTM6KDQzrygvELAoLRCxKCwQLykvETApLRExKSwR"
    "rykvErApLhKxKSwSLyovEzAqLhMxKiwTqyooFawqKRWtKioVriorFa8qLBWwKi0VsSovFbIqMBWz"
    "KjEVtCoxFbUqMhW2KjMVKysoGCwrKRgtKyoYLisrGC8rLBgwKy0YMSsvGDIrMBgzKzEYNCsxGDUr"
    "Mhg2KzMYqysoG6wrKRutKyobrisrG68rLBuwKy0bsSsvG7IrMBuzKzEbtCsxG7UrMhu2KzMbuys4"
    "NbwrOTW9Kzo1vis7NSssKB4sLCkeLSwqHi4sKx4vLCweMCwtHjEsLx4yLDAeMywxHjQsMR41LDIe"
    "NiwzHjssODg8LDk4PSw6OD4sOzi7LDg7vCw5O70sOju+LDs7Oy04PjwtOT49LTo+Pi07PqUtKxam"
    "LSsYpy0rG6gtKx2vLTw+sC08O7EtPDiyLTw1sy00MLQtNDG1LTQyti00M7ctNzW4LTc4uS03O7ot"
    "Nz67LTswvC07Mb0tOzK+LTszJS4qFiYuKhgnLiobKC4qHS8uPD4wLjw7MS48ODIuPDUzLjQwNC40"
    "MTUuNDI2LjQzNy43NTguNzg5Ljc7Oi43PjsuOzA8LjsxPS47Mj4uOzOlLikWpi4pGKcuKRuoLikd"
    "ry49PrAuPTuxLj04si49NbMuNTC0LjUxtS41MrYuNTO3LjY1uC42OLkuNju6LjY+uy46MLwuOjG9"
    "Ljoyvi46MyUvKBYmLygYJy8oGygvKB0vLz0+MC89OzEvPTgyLz01My81MDQvNTE1LzUyNi81Mzcv"
    "NjU4LzY4OS82OzovNj47LzowPC86MT0vOjI+LzozmS8wE5ovMBKbLzARnC8wEJ0vLB2eLywbny8s"
    "GKAvLBahLy8Toi8vEqMvLxGkLy8QpS83FqYvNxinLzcbqC83Ha8vPj6wLz47sS8+OLIvPjWzLzYw"
    "tC82MbUvNjK2LzYzty81NbgvNTi5LzU7ui81PrsvOTC8LzkxvS85Mr4vOTMZMDATGjAwEhswMBEc"
    "MDAQHTAsHR4wLBsfMCwYIDAsFiEwLxMiMC8SIzAvESQwLxAlMDcWJjA3GCcwNxsoMDcdLzA+PjAw"
    "PjsxMD44MjA+NTMwNjA0MDYxNTA2MjYwNjM3MDU1ODA1ODkwNTs6MDU+OzA5MDwwOTE9MDkyPjA5"
    "M5kwMROaMDESmzAxEZwwMRCdMC0dnjAtG58wLRigMC0WoTAuE6IwLhKjMC4RpDAuEKUwNhamMDYY"
    "pzA2G6gwNh2vMD8+sDA/O7EwPziyMD81szA3MLQwNzG1MDcytjA3M7cwNDW4MDQ4uTA0O7owND67"
    "MDgwvDA4Mb0wODK+MDgzGTExExoxMRIbMTERHDExEB0xLR4eMS0bHzEtGCAxLRUhMS4TIjEuEiMx"
    "LhEkMS4QJTE2FSYxNhgnMTYbKDE2Hi8xPz4wMT87MTE/ODIxPzUzMTcwNDE3MTUxNzI2MTczNzE0"
    "NTgxNDg5MTQ7OjE0PjsxODA8MTgxPTE4Mj4xODOZMTITmjEyEpsxMhGcMTIQnTEuHp4xLhufMS4Y"
    "oDEuFaExLROiMS0SozEtEaQxLRClMTUVpjE1GKcxNRuoMTUerzE/PrAxPzuxMT84sjE/NbMxNzC0"
    "MTcxtTE3MrYxNzO3MTQ1uDE0OLkxNDu6MTQ+uzE4MLwxODG9MTgyvjE4MxkyMhMaMjISGzIyERwy"
    "MhAdMi4eHjIuGx8yLhggMi4VITItEyIyLRIjMi0RJDItECUyNRUmMjUYJzI1GygyNR47MjM+PDIy"
    "Pj0yMT4+MjA+mTIzE5oyMxKbMjMRnDIzEJ0yLx6eMi8bnzIvGKAyLxWhMiwTojIsEqMyLBGkMiwQ"
    "pTI0FaYyNBinMjQbqDI0HrsyMzu8MjI7vTIxO74yMDsZMzMTGjMzEhszMxEcMzMQHTMvHh4zLxsf"
    "My8YIDMvFSEzLBMiMywSIzMsESQzLBAlMzQVJjM0GCczNBsoMzQeKjMXMyszFzIsMxcxLTMXMDMz"
    "JzA0MyYwNTMlMDYzJDA7MzM4PDMyOD0zMTg+MzA4mTMzE5ozMxKbMzMRnDMzEJ0zLx6eMy8bnzMv"
    "GKAzLxWhMywTojMsEqMzLBGkMywQpTM0FaYzNBinMzQbqDM0HqozFjOrMxYyrDMWMa0zFjCzMycx"
    "tDMmMbUzJTG2MyQxuzMzNbwzMjW9MzE1vjMwNRk0Mx4aNDIeGzQxHhw0MB4qNBUzKzQVMiw0FTEt"
    "NBUwMzQnMjQ0JjI1NCUyNjQkMpk0MxuaNDIbmzQxG5w0MBuqNBQzqzQUMqw0FDGtNBQwszQnM7Q0"
    "JjO1NCUztjQkMxk1MxgaNTIYGzUxGBw1MBgeNRw0HzUdNCA1HjQhNR80IjUQNCM1ETQkNRI0JTUT"
    "NCY1FDQnNRU0KDUWNCk1FzQqNRg0KzUZNCw1GjQtNRs0LzUgNDA1ITQxNSI0MjUjNDM1JDQ0NSU0"
    "NTUmNDY1JzQ3NSg0ODUpNDk1KjQ6NSs0OzUsNDw1LTQ9NS40PjUvNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUzFZo1MhWbNTEVnDUwFZ41HDSfNR00oDUeNKE1HzSiNRA0ozURNKQ1"
    "EjSlNRM0pjUUNKc1FTSoNRY0qTUXNKo1GDSrNRk0rDUaNK01GzSvNSA0sDUhNLE1IjSyNSM0szUk"
    "NLQ1JTS1NSY0tjUnNLc1KDS4NSk0uTUqNLo1KzS7NSw0vDUtNL01LjS+NS80BTYbEQY2GhEHNhkR"
    "CDYYEQk2FxEKNhYRCzYVEQw2FBEeNhw0HzYdNCA2HjQhNh80IjYQNCM2ETQkNhI0JTYTNCY2FDQn"
    "NhU0KDYWNCk2FzQqNhg0KzYZNCw2GjQtNhs0LzYgNDA2ITQxNiI0MjYjNDM2JDQ0NiU0NTYmNDY2"
    "JzQ3Nig0ODYpNDk2KjQ6Nis0OzYsNDw2LTQ9Ni40PjYvNIU2GxKGNhoShzYZEog2GBKJNhcSijYW"
    "Eos2FRKMNhQSnjYcNJ82HTSgNh40oTYfNKI2EDSjNhE0pDYSNKU2EzSmNhQ0pzYVNKg2FjSpNhc0"
    "qjYYNKs2GTSsNho0rTYbNK82IDSwNiE0sTYiNLI2IzSzNiQ0tDYlNLU2JjS2Nic0tzYoNLg2KTS5"
    "Nio0ujYrNLs2LDS8Ni00vTYuNL42LzQFNxsTBjcaEwc3GRMINxgTCTcXEwo3FhMLNxUTDDcUEx43"
    "HDQfNx00IDceNCE3HzQiNxA0IzcRNCQ3EjQlNxM0JjcUNCc3FTQoNxY0KTcXNCo3GDQrNxk0LDca"
    "NC03GzQvNyA0MDchNDE3IjQyNyM0MzckNDQ3JTQ1NyY0NjcnNDc3KDQ4Nyk0OTcqNDo3KzQ7Nyw0"
    "PDctND03LjQ+Ny80gTcQFII3ERSDNxIUhDcTFIU3FBSGNxUUhzcWFIg3FxSJNxgUijcZFIs3GhSM"
    "NxsUjTccFI43HRSPNx4UkDcfFJE3IBSSNyEUkzciFJQ3IxSVNyQUljclFJc3JhSYNycUnjccNZ83"
    "HTWgNx41oTcfNaI3EDWjNxE1pDcSNaU3EzWmNxQ1pzcVNag3FjWpNxc1qjcYNas3GTWsNxo1rTcb"
    "Na83IDWwNyE1sTciNbI3IzWzNyQ1tDclNbU3JjW2Nyc1tzcoNbg3KTW5Nyo1ujcrNbs3LDW8Ny01"
    "vTcuNb43LzUBOBAVAjgRFQM4EhUEOBMVBTgUFQY4FRUHOBYVCDgXFQk4GBUKOBkVCzgaFQw4GxUN"
    "OBwVDjgdFQ84HhUQOB8VETggFRI4IRUTOCIVFDgjFRU4JBUWOCUVFzgmFRg4JxUeOBw2HzgdNiA4"
    "HjYhOB82IjgQNiM4ETYkOBI2JTgTNiY4FDYnOBU2KDgWNik4FzYqOBg2KzgZNiw4GjYtOBs2Lzgg"
    "NjA4ITYxOCI2MjgjNjM4JDY0OCU2NTgmNjY4JzY3OCg2ODgpNjk4KjY6OCs2OzgsNjw4LTY9OC42"
    "PjgvNoE4EBaCOBEWgzgSFoQ4ExaFOBQWhjgVFoc4FhaIOBcWiTgYFoo4GRaLOBoWjDgbFo04HBaO"
    "OB0WjzgeFpA4HxaROCAWkjghFpM4IhaUOCMWlTgkFpY4JRaXOCYWmDgnFp44HDefOB03oDgeN6E4"
    "HzeiOBA3ozgRN6Q4EjelOBM3pjgUN6c4FTeoOBY3qTgXN6o4GDerOBk3rDgaN604GzevOCA3sDgh"
    "N7E4IjeyOCM3szgkN7Q4JTe1OCY3tjgnN7c4KDe4OCk3uTgqN7o4Kze7OCw3vDgtN704Lje+OC83"
    "ATkQFwI5ERcDORIXBDkTFwU5FBcGORUXBzkWFwg5FxcJORgXCjkZFws5GhcMORsXDTkcFw45HRcP"
    "OR4XEDkfFxE5IBcSOSEXEzkiFxQ5IxcVOSQXFjklFxc5JhcYOScXHjkcOB85HTggOR44ITkfOCI5"
    "EDgjORE4JDkSOCU5EzgmORQ4JzkVOCg5FjgpORc4KjkYOCs5GTgsORo4LTkbOC85IDgwOSE4MTki"
    "ODI5IzgzOSQ4NDklODU5Jjg2OSc4NzkoODg5KTg5OSo4OjkrODs5LDg8OS04PTkuOD45LziBORAY"
    "gjkRGIM5EhiEORMYhTkUGIY5FRiHORYYiDkXGIk5GBiKORkYizkaGIw5GxiNORwYjjkdGI85HhiQ"
    "OR8YkTkgGJI5IRiTOSIYlDkjGJU5JBiWOSUYlzkmGJg5JxieORw6nzkdOqA5HjqhOR86ojkQOqM5"
    "ETqkORI6pTkTOqY5FDqnORU6qDkWOqk5FzqqORg6qzkZOqw5GjqtORs6rzkgOrA5ITqxOSI6sjkj"
    "OrM5JDq0OSU6tTkmOrY5Jzq3OSg6uDkpOrk5Kjq6OSs6uzksOrw5LTq9OS46vjkvOgE6EBkCOhEZ"
    "AzoSGQQ6ExkFOhQZBjoVGQc6FhkIOhcZCToYGQo6GRkLOhoZDDobGQ06HBkOOh0ZDzoeGRA6HxkR"
    "OiAZEjohGRM6IhkUOiMZFTokGRY6JRkXOiYZGDonGR46HDsfOh07IDoeOyE6HzsiOhA7IzoROyQ6"
    "EjslOhM7JjoUOyc6FTsoOhY7KToXOyo6GDsrOhk7LDoaOy06GzsvOiA7MDohOzE6IjsyOiM7Mzok"
    "OzQ6JTs1OiY7NjonOzc6KDs4Oik7OToqOzo6Kzs7Oiw7PDotOz06Ljs+Oi87gToQGoI6ERqDOhIa"
    "hDoTGoU6FBqGOhUahzoWGog6FxqJOhgaijoZGos6GhqMOhsajTocGo46HRqPOh4akDofGpE6IBqS"
    "OiEakzoiGpQ6IxqVOiQaljolGpc6JhqYOicanjocO586HTugOh47oTofO6I6EDujOhE7pDoSO6U6"
    "EzumOhQ7pzoVO6g6FjupOhc7qjoYO6s6GTusOho7rTobO686IDuwOiE7sToiO7I6IzuzOiQ7tDol"
    "O7U6Jju2Oic7tzooO7g6KTu5Oio7ujorO7s6LDu8Oi07vTouO746LzsBOxAbAjsRGwM7EhsEOxMb"
    "BTsUGwY7FRsHOxYbCDsXGwk7GBsKOxkbCzsaGww7GxsNOxwbDjsdGw87HhsQOx8bETsgGxI7IRsT"
    "OyIbFDsjGxU7JBsWOyUbFzsmGxg7JxseOxw8HzsdPCA7HjwhOx88IjsQPCM7ETwkOxI8JTsTPCY7"
    "FDwnOxU8KDsWPCk7FzwqOxg8KzsZPCw7GjwtOxs8LzsgPDA7ITwxOyI8MjsjPDM7JDw0OyU8NTsm"
    "PDY7Jzw3Oyg8ODspPDk7Kjw6Oys8OzssPDw7LTw9Oy48PjsvPIE7EByCOxEcgzsSHIQ7ExyFOxQc"
    "hjsVHIc7FhyIOxcciTsYHIo7GRyLOxocjDsbHI07HByOOx0cjzseHJA7HxyROyAckjshHJM7IhyU"
    "OyMclTskHJY7JRyXOyYcmDsnHJ47HD2fOx09oDsePaE7Hz2iOxA9ozsRPaQ7Ej2lOxM9pjsUPac7"
    "FT2oOxY9qTsXPao7GD2rOxk9rDsaPa07Gz2vOyA9sDshPbE7Ij2yOyM9szskPbQ7JT21OyY9tjsn"
    "Pbc7KD24Oyk9uTsqPbo7Kz27Oyw9vDstPb07Lj2+Oy89ATwQHQI8ER0DPBIdBDwTHQU8FB0GPBUd"
    "BzwWHQg8Fx0JPBgdCjwZHQs8Gh0MPBsdDTwcHQ48HR0PPB4dEDwfHRE8IB0SPCEdEzwiHRQ8Ix0V"
    "PCQdFjwlHRc8Jh0YPCcdHjwUMB88FTAgPBYwITwXMCI8FzAjPBcxJDwXMiU8FzMmPBczJzwWMyg8"
    "FTMpPBQzKjwUMys8FDIsPBQxLTwUMC88JzAwPCcxMTwnMjI8JzMzPCczNDwmMzU8JTM2PCQzNzwk"
    "Mzg8JDI5PCQxOjwkMDs8JDA8PCUwPTwmMD48JzCBPBAegjwRHoM8Eh6EPBMehTwUHoY8FR6HPBYe"
    "iDwXHok8GB6KPBkeizwaHow8Gx6NPBwejjwdHo88Hh6QPB8ekTwgHpI8IR6TPCIelDwjHpU8JB6W"
    "PCUelzwmHpg8Jx6ePBw+nzwdPqA8Hj6hPB8+ojwQPqM8ET6kPBI+pTwTPqY8FD6nPBU+qDwWPqk8"
    "Fz6qPBg+qzwZPqw8Gj6tPBs+rzwgPrA8IT6xPCI+sjwjPrM8JD60PCU+tTwmPrY8Jz63PCg+uDwp"
    "Prk8Kj66PCs+uzwsPrw8LT69PC4+vjwvPgE9EB8CPREfAz0SHwQ9Ex8FPRQfBj0VHwc9Fh8IPRcf"
    "CT0YHwo9GR8LPRofDD0bHw09HB8OPR0fDz0eHxA9Hx8RPSAfEj0hHxM9Ih8UPSMfFT0kHxY9JR8X"
    "PSYfGD0nHx49HD8fPR0/ID0ePyE9Hz8iPRA/Iz0RPyQ9Ej8lPRM/Jj0UPyc9FT8oPRY/KT0XPyo9"
    "GD8rPRk/LD0aPy09Gz8vPSA/MD0hPzE9Ij8yPSM/Mz0kPzQ9JT81PSY/Nj0nPzc9KD84PSk/OT0q"
    "Pzo9Kz87PSw/PD0tPz09Lj8+PS8/hT0cEIY9HRCHPR4QiD0fEIk9IBCKPSEQiz0iEIw9IxCmPRgw"
    "pz0ZMKg9GjCpPRswsz0oMLQ9KTC1PSowtj0rMAU+EB8GPhAfBz4QHwg+EB8JPhAfCj4QHws+EB8M"
    "PhAfJj4YMSc+GTEoPhoxKT4bMTM+KDE0PikxNT4qMTY+KzGFPhwShj4dEoc+HhKIPh8SiT4gEoo+"
    "IRKLPiISjD4jEqY+GDKnPhkyqD4aMqk+GzKzPigytD4pMrU+KjK2PisyBT8cEwY/HRMHPx4TCD8f"
    "Ewk/IBMKPyETCz8iEww/IxMmPxgzJz8ZMyg/GjMpPxszMz8oMzQ/KTM1PyozNj8rMw=="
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
