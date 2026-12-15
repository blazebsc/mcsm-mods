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
    "hiEXBYchFwaIIRcHiSEYD4ohGA+LIRgPjCEYDo0hGA2OIRgMjyEYC5AhGAqRIQ8AkiEOAJMhDQCU"
    "IQwAlSELAJYhCgCXIQkAmCEIAMIhMALDITECxCEyAsUhMwLGITQCxyE0AsghNQLJITYCyiE3Aswh"
    "KAvUIS8L1iEqANchKgHYISoC2SEqA9ohKgTbISoF3CEqBt0hKgfeISoHBCIWAwUiFgQGIhYFByIW"
    "BggiFgcJIhkPCiIZDwsiGQ8MIhkODSIZDQ4iGQwPIhkLECIZChEiDwESIg4BEyINARQiDAEVIgsB"
    "FiIKARciCQEYIggBQiIwA0MiMQNEIjIDRSIzA0YiMwNHIjQDSCI1A0kiNgNKIjcDTCIoDE0iKQxO"
    "IioMTyIrDFAiLAxRIiwMUiItDFMiLgxUIi8LViIrAFciKwFYIisCWSIrA1oiKwRbIisFXCIrBl0i"
    "KwdeIisHhCIVA4UiFQSGIhUFhyIVBogiFQeJIhoPiiIaD4siGg+MIhoOjSIaDY4iGgyPIhoLkCIa"
    "CpEiDwKSIg4CkyINApQiDAKVIgsCliIKApciCQKYIggCnSIODZ4iCgmfIgsJoCIMCaEiDQmiIgkN"
    "wiIwBMMiMQTEIjIExSIzBMYiMwTHIjQEyCI1BMkiNgTKIjcEzCIoDM0iKQzOIioMzyIrDNAiLAzR"
    "IiwM0iItDNMiLgzUIi8M1iIrANciKwHYIisC2SIrA9oiKwTbIisF3CIrBt0iKwfeIisHBCMUAwUj"
    "FAQGIxQFByMUBggjFAcJIxsPCiMbDwsjGw8MIxsODSMbDQ4jGwwPIxsLECMbChEjDwMSIw4DEyMN"
    "AxQjDAMVIwsDFiMKAxcjCQMYIwgDHiMNDR8jDA0gIwsNISMKDUIjMAVDIzEFRCMyBUUjMwVGIzMF"
    "RyM0BUgjNQVJIzYFSiM3BUwjKA1NIykNTiMqDU8jKw1QIysNUSMsDVIjLQ1TIy4NVCMvDVYjLABX"
    "IywBWCMsAlkjLANaIywEWyMsBVwjLAZdIywHXiMsB4QjEwOFIxMEhiMTBYcjEwaIIxMHiSMcD4oj"
    "HA+LIxwPjCMcDo0jHA2OIxwMjyMcC5AjHAqRIw8EkiMOBJMjDQSUIwwElSMLBJYjCgSXIwkEmCMI"
    "BJ4jDQ6fIwwOoCMLDqEjCg7CIzAGwyMxBsQjMgbFIzMGxiMzBscjNAbIIzUGySM2BsojNwbMIygO"
    "zSMpDs4jKg7PIysO0CMrDtEjLA7SIy0O0yMuDtQjLw7WIy0A1yMtAdgjLQLZIy0D2iMtBNsjLQXc"
    "Iy0G3SMtB94jLQcEJBIDBSQSBAYkEgUHJBIGCCQSBwkkHQ8KJB0PCyQdDwwkHQ4NJB0NDiQdDA8k"
    "HQsQJB0KESQPBRIkDgUTJA0FFCQMBRUkCwUWJAoFFyQJBRgkCAUeJAoNHyQLDSAkDA0hJA0NQiQw"
    "B0MkMQdEJDIHRSQzB0YkMwdHJDQHSCQ1B0kkNgdKJDcHTCQoD00kKQ9OJCoPTyQrD1AkKw9RJCwP"
    "UiQtD1MkLg9UJC8PViQuAFckLgFYJC4CWSQuA1okLgRbJC4FXCQuBl0kLgdeJC4HhCQRA4UkEQSG"
    "JBEFhyQRBogkEQeJJB4PiiQeD4skHg+MJB4OjSQeDY4kHgyPJB4LkCQeCpEkDwaSJA4GkyQNBpQk"
    "DAaVJAsGliQKBpckCQaYJAgG1iQvANckLwHYJC8C2SQvA9okLwTbJC8F3CQvBt0kLwfeJC8HBCUQ"
    "AwUlEAQGJRAFByUQBgglEAcJJR8PCiUfDwslHw8MJR8ODSUfDQ4lHwwPJR8LECUfChElDwcSJQ4H"
    "EyUNBxQlDAcVJQsHFiUKBxclCQcYJQgHRSUwCEYlMQhHJTIISCUzCEklNAhKJTUISyU2CEwlNwhP"
    "JToIUCU7CFElOwhSJTwIUyU9CFQlPghVJT8IViUgCFclIQhYJSIIWSUjCFolJAhbJSUIXCUmCF0l"
    "JwiJJQAKiiUBCoslAgqMJQMKjSUECo4lBQqPJQYKkCUHCpElCAqSJQkKkyUKCpQlCwqVJQwKliUN"
    "CpclDgqYJQ8KmSUQCpolEQqbJRIKnCUTCp0lFAqeJRUKnyUWCqAlFwqlJQoLqCUOC8UlMAnGJTEJ"
    "xyUyCcglMwnJJTQJyiU1CcslNgnMJTcJzSU4Cc4lOQnPJToJ0CU7CdElOwnSJTwJ0yU9CdQlPgnV"
    "JT8J1iUgCdclIQnYJSIJ2SUjCdolJAnbJSUJ3CUmCd0lJwkJJgALCiYBCwsmAgsMJgMLDSYECw4m"
    "BQsPJgYLECYHCxEmCAsSJgkLEyYKCxQmCwsVJgwLFiYNCxcmDgsYJg8LGSYQCxomEQsbJhILHCYT"
    "Cx0mFAseJhULHyYWCyAmFwtFJjAKRiYxCkcmMgpIJjMKSSY0CkomNQpLJjYKTCY3Ck0mOApOJjkK"
    "TyYnC1AmMAtRJjsKUiY8ClMmPQpUJj4KVSY/ClYmIApXJiEKWCYiClkmIwpaJiQKWyYlClwmJgpd"
    "JicKiSYADIomAQyLJgIMjCYDDI0mBAyOJgUMjyYGDJAmBwyRJggMlCYLDJUmDAyYJg8MmSYQDJom"
    "EQybJhIMnCYTDJ0mFAyeJhUMnyYWDKAmFwymJgsOpyYMDsUmMAvGJjELxyYyC8gmMwvJJjQLyiY1"
    "C8smNgvMJjcLzSY4C84mOQvPJicL0CYwDNEmJwrSJjwL0yY9C9QmPgvVJj8L1iYgC9cmIQvYJiIL"
    "2SYjC9omJAvbJiUL3CYmC90mJwsJJwANCicBDQsnAg0MJwMNDScEDQ4nBQ0PJwYNECcHDREnCA0U"
    "JwsNFScMDRgnDw0ZJxANGicRDRsnEg0cJxMNHScUDR4nFQ0fJxYNICcXDUUnMAtIJzMMSSc0C0on"
    "NQtLJzYLTCc3C00nOAtOJzkLTyc6C1AnOwtRJycKUic4DFMnPQxUJz4MVSc/DFYnIAxXJyEMWCci"
    "DFknIwxaJyQMXScnDIQnDQ6JJwAOiicBDosnAg6MJwMOjScEDo4nBQ6PJwYOkCcHDpEnCA6SJwkO"
    "kycKDpQnCw6VJwwOlicNDpcnDg6YJw8OmScQDponEQ6bJxIOnCcTDp0nFA6eJxUOnycWDqAnFw6l"
    "Jw4OpicMDqcnCw6oJwkOyCczDMknNAzKJzUMyyc2DMwnNwzNJzgMzic5DM8nMArQJzAK0Sc8DNIn"
    "PwzTJz0M1Cc+DNUnPwzWJyAM1ychDNgnIgzZJyMM2ickDAIoCgkEKAsOCSgADwooAQ8LKAIPDCgD"
    "Dw0oBA8OKA0NDygODRAoDw0RKAgNEigJDRMoCg0UKAsNFSgMDRYoDQ0XKA4NGCgPDRkoCA0aKAkN"
    "GygKDRwoEw8dKBQPHigVDx8oFg8gKBcPJigMDicoCw5IKDMNSSg0DUooNQ1LKDYNTCg3DU0oOA1O"
    "KDkNTyg6DVAoOw1RKDwNUig8DVMoPQ1UKD4NVSg/DVYoIA1XKCENWCgiDVkoIw1aKCQNgigMCYko"
    "AA+KKAEPiygCD4woAw+NKAQPjigNDo8oDg6QKA8OkSgIDpIoCQ6TKAoOlCgLDpUoDA6WKA0OlygO"
    "DpgoDw6ZKAgOmigJDpsoCg6cKBMPnSgUD54oFQ+fKBYPoCgXD6YoCw6nKAwOyCgzDskoNA7KKDUO"
    "yyg2DswoNw7NKDgOzig5Ds8oOg7QKDsO0Sg8DtIoPA7TKD0O1Cg+DtUoPw7WKCAO1yghDtgoIg7Z"
    "KCMO2igkDgIpDQkJKQAPCikBDwspAg8MKQMPDSkEDw4pDQ8PKQ4PECkPDxEpCA8SKQkPEykKDxQp"
    "Cw8VKQwPFikNDxcpDg8YKQ8PGSkIDxopCQ8bKQoPHCkTDx0pFA8eKRUPHykWDyApFw8mKQsJJykM"
    "CUopNQ9LKTYPTCk3D00pOA9OKTkPTyk6D1ApOw9RKTwPUik8D1MpPQ9UKT4PVSk/D1YpIA9XKSEP"
    "WCkiD5EpCAiSKQkIkykKCJQpCwiVKQwIlikNCJcpDgiYKQ8IESoICRIqCQkTKgoJFCoLCRUqDAkW"
    "Kg0JFyoOCRgqDwmBKg0IgioMCIMqCAqEKg8KkSoICpIqCQqTKgoKlCoLCpUqDAqWKg0KlyoOCpgq"
    "DwoBKw4IAisOCAMrCAoEKw8KESsICRIrCQkTKwoJFCsLCRUrDAkWKw0JFysOCRgrDwmRKwgKkisJ"
    "CpMrCgqUKwsKlSsMCpYrDQqXKw4KmCsPCg=="
)

FEMALE_HEAD_MAP_B64 = (
    "TB84CE0fOQhOHzoITx87CFAfPAhRHz0IUh8/CFMfLgdUHy8HVR8vB2wfKAdtHykHbh8qB28fKwdw"
    "HywHcR8tB3IfLgfMHzgJzR83CM4fNgjPHzUI0B80CNEfNAjSHzMI0x8yCNQfMQjVHzAI7B8oBu0f"
    "KQbuHyoG7x8rBvAfLAbxHy0G8h8uBkwgOApNIDkKTiA6Ck8gOwpQIDwKUSA+ClIgPwpUIC8FVSAv"
    "BWwgKAVtICkFbiAqBW8gKwVwICwFcSAtBXIgLgXMIDgKzSA5Cs4gOgrPIDsK0CA8CtEgPgrSID8K"
    "1CAvBdUgLwXsICgE7SApBO4gKgTvICsE8CAsBPEgLQTyIC4ETCE4C00hOQtOIToLTyE7C1AhPAtR"
    "IT4LUiE/C1QhLwRVIS8EVyENClghDgpbIQkKXCEKCmwhKANtISkDbiEqA28hKwNwISwDcSEtA3Ih"
    "LgOEIRcDhSEXBIYhFwWHIRcGiCEXB4khGA+KIRgPiyEYD4whGA6NIRgNjiEYDI8hGAuQIRgKkSEP"
    "AJIhDgCTIQ0AlCEMAJUhCwCWIQoAlyEJAJghCADMITgLzSE5DM4hOgzPITsM0CE8DNEhPgzSIT8M"
    "1CEvA9UhLwPsISgC7SEpAu4hKgLvISsC8CEsAvEhLQLyIS4CBCIWAwUiFgQGIhYFByIWBggiFgcJ"
    "IhkPCiIZDwsiGQ8MIhkODSIZDQ4iGQwPIhkLECIZChEiDwESIg4BEyINARQiDAEVIgsBFiIKARci"
    "CQEYIggBTCI4DE0iOQxOIjoMTyI7DFAiPAxRIj4MUiI/DFQiLwJVIi8CbCIoAm0iKQJuIioCbyIr"
    "AnAiLAJxIi0CciIuAoQiFQOFIhUEhiIVBYciFQaIIhUHiSIaD4oiGg+LIhoPjCIaDo0iGg2OIhoM"
    "jyIaC5AiGgqRIg8CkiIOApMiDQKUIgwClSILApYiCgKXIgkCmCIIApwiDg2dIg4PniIKCZ8iCwmg"
    "IgwJoSINCaIiCQ+jIgkNpCIOD6UiCgmmIgsJpyIMCagiDQmpIgkPqiIJDswiOA3NIjkNziI6Dc8i"
    "Ow3QIjwN0SI+DdIiPw3UIi8B1SIvAewiKAHtIikB7iIqAe8iKwHwIiwB8SItAfIiLgEEIxQDBSMU"
    "BAYjFAUHIxQGCCMUBwkjGw8KIxsPCyMbDwwjGw4NIxsNDiMbDA8jGwsQIxsKESMPAxIjDgMTIw0D"
    "FCMMAxUjCwMWIwoDFyMJAxgjCAMeIw0PHyMMDyAjCw8hIwoPJSMNDyYjDA8nIwsPKCMKD0wjOA1N"
    "IzkNTiM6DU8jOw1QIzwNUSM+DVIjPw1TIy4AVCMvAFUjLwBsIygAbSMpAG4jKgBvIysAcCMsAHEj"
    "LQCEIxMDhSMTBIYjEwWHIxMGiCMTB4kjHA+KIxwPiyMcD4wjHA6NIxwNjiMcDI8jHAuQIxwKkSMP"
    "BJIjDgSTIw0ElCMMBJUjCwSWIwoElyMJBJgjCASeIw0OnyMMDqAjCw6hIwoOpSMNDqYjDA6nIwsO"
    "qCMKDswjOA7NIzkOziM6Ds8jOw7QIzwO0SM+DtIjPw7TIy4A1CMvANUjLwAEJBIDBSQSBAYkEgUH"
    "JBIGCCQSBwkkHQ8KJB0PCyQdDwwkHQ4NJB0NDiQdDA8kHQsQJB0KESQPBRIkDgUTJA0FFCQMBRUk"
    "CwUWJAoFFyQJBRgkCAUeJAoPHyQLDyAkDA8hJA0PJSQKDyYkCw8nJAwPKCQND0wkOA9NJDkPTiQ6"
    "D08kOw9QJDwPUSQ+D1IkPw+EJBEDhSQRBIYkEQWHJBEGiCQRB4kkHg+KJB4PiyQeD4wkHg6NJB4N"
    "jiQeDI8kHguQJB4KkSQPBpIkDgaTJA0GlCQMBpUkCwaWJAoGlyQJBpgkCAbOJDoPzyQ7D9AkPA/R"
    "JD4PBCUQAwUlEAQGJRAFByUQBgglEAcJJR8PCiUfDwslHw8MJR8ODSUfDQ4lHwwPJR8LECUfChEl"
    "DwcSJQ4HEyUNBxQlDAcVJQsHFiUKBxclCQcYJQgHiSUACoolAQqLJQIKjCUDCo0lBAqOJQUKjyUG"
    "CpAlBwqRJQgKkiUJCpMlCgqUJQsKlSUMCpYlDQqXJQ4KmCUPCpklEAqaJREKmyUSCpwlEwqdJRQK"
    "niUVCp8lFgqgJRcKpSUKC6glDgvHJSgIyCUpCMslIAjMJSEIzSUiCM4lIwjPJSQI0CUwCNElMQjS"
    "JTII0yUzCNQlNAjVJTQI1iU1CNclNgjYJTcI2SUsCNolLQjbJS4I3CUvCN0lLwgJJgALCiYBCwsm"
    "AgsMJgMLDSYECw4mBQsPJgYLECYHCxEmCAsSJgkLEyYKCxQmCwsVJgwLFiYNCxcmDgsYJg8LGSYQ"
    "CxomEQsbJhILHCYTCx0mFAseJhULHyYWCyAmFwtHJigJSCYpCUsmIAlMJiEJTSYiCU4mIwlPJiQJ"
    "UCYwCVEmMQlSJjIJUyYzCVQmNAlVJjQJViY1CVcmNglYJjcJWSYsCVomLQlbJi4JXCYvCV0mLwlp"
    "JioIaiYrCGsmLAhsJi0IbSYuCG4mLwiCJggOgyYJDoQmCw6FJg8OhiYIDokmAAyKJgEMiyYCDIwm"
    "AwyNJgQMjiYFDI8mBgyQJgcMkSYIDJQmCwyVJgwMmCYPDJkmEAyaJhEMmyYSDJwmEwydJhQMniYV"
    "DJ8mFgygJhcMpSYKDqYmCg6nJg0OqCYNDscmKArIJikKyyYgCswmIQrNJiIKziYjCs8mJArQJjAK"
    "0SYxCtImMgrTJjMK1CY0CtUmNArWJjUK1yY2CtgmNwrcJi8K3SYvCukmKgjqJisI7iYvCAInDQ8D"
    "JwsOBCcIDgUnDw8GJwgPCScADQonAQ0LJwINDCcDDQ0nBA0OJwUNDycGDRAnBw0RJwgNFCcLDRUn"
    "DA0YJw8NGScQDRonEQ0bJxINHCcTDR0nFA0eJxUNHycWDSAnFw0lJwwOJicMDicnCw4oJwsORyco"
    "CkgnKQpLJyAKTCchCk0nIgpOJyMKTyckClAnMApRJzEKUicyClMnMwpUJzQKVSc0ClYnNQpXJzYK"
    "WCc3ClwnLwpdJy8KgicKD4MnCg6EJwoIhScND4YnCg6JJwAOiicBDosnAg6MJwMOjScEDo4nBQ6P"
    "JwYOkCcHDpEnCA6SJwkOkycKDpQnCw6VJwwOlicNDpcnDg6YJw8OmScQDponEQ6bJxIOnCcTDp0n"
    "FA6eJxUOnycWDqAnFw6lJw4PpicMD6cnCw+oJwkPyycgC8wnIQvNJyILzicjC88nJAvQJyQL0Scx"
    "C9InMgvTJzML1Cc0C9UnNAvWJzUL1yc2C9gnNwsCKAsPAygLDgQoCwgFKAwPBigMDgkoAA8KKAEP"
    "CygCDwwoAw8NKAQPDigNDQ8oDg0QKA8NESgIDRIoCQ0TKAoNFCgLDRUoDA0WKA0NFygODRgoDw0Z"
    "KAgNGigJDRsoCg0cKBMPHSgUDx4oFQ8fKBYPICgXDyYoDA4nKAsOSyggDEwoIQtNKCILTigjC08o"
    "JAtQKCQLUSgxC1IoMgtTKDMLVCg0C1UoNAtWKDULVyg2C1goNwuCKAwPgygMDoQoDAiFKAsPhigN"
    "DokoAA+KKAEPiygCD4woAw+NKAQPjigNDo8oDg6QKA8OkSgIDpIoCQ6TKAoOlCgLDpUoDA6WKA0O"
    "lygODpgoDw6ZKAgOmigJDpsoCg6cKBMPnSgUD54oFQ+fKBYPoCgXD6YoCw+nKAwPyyggDMwoIQzN"
    "KCIMzigjDM8oJAzQKCQM0SgxDNIoMgzTKDMM1Cg0DNUoNAzWKDUM1yg2DNgoNwwCKQ0PAykNDgQp"
    "DQgFKQoPCSkADwopAQ8LKQIPDCkDDw0pBA8OKQ0PDykODxApDw8RKQgPEikJDxMpCg8UKQsPFSkM"
    "DxYpDQ8XKQ4PGCkPDxkpCA8aKQkPGykKDxwpEw8dKRQPHikVDx8pFg8gKRcPJikLCScpDAlLKSAN"
    "TCkhDU0pIg1OKSMNTykkDVApJA1RKTENUikyDVMpMw1UKTQNVSk0DVYpNQ1XKTYNWCk3DYQpCweR"
    "KQgIkikJD5MpCg+UKQsPlSkMD5YpDQ+XKQ4PmCkPCMspIA3MKSENzSkiDc4pIw3PKSQN0CkkDdEp"
    "JQ3SKTIN0ykzDdQpNA3VKTQN1ik1DdcpNg3YKTcNDCoIDw4qDg8QKggIESoPDxIqCQgTKgoIFCoL"
    "CBUqDAgWKg0IFyoOCBgqCA8ZKg8ISyogDkwqIQ5NKiIOVio1DlcqNg5YKjcOgSoJCIIqDg+MKggP"
    "jSoPCI4qDg+PKggIkCoICZEqDg+SKgkJkyoKCZQqCwmVKgwJlioNCZcqDgmYKgkPmSoPCcsqIA/X"
    "KjYP2Co3DwErCQgCKw0PDCsIDw0rDwkOKw4PDysICRArCAoRKwgJEisODxMrDQ8UKwwPFSsLDxYr"
    "Cg8XKwkPGCsPCRkrDwqBKwoIgisPCoMrDwqMKwkPjSsPCo4rDw+PKwgKkSsICpIrCQqTKwoKlCsL"
    "CpUrDAqWKw0KlysOCpgrDwqgKwsOoSsMDgwsCQ8NLAsODiwPDyAsCw4hLAwOjCwJD44sDw8="
)

# Body pixel maps derived 2026-12-15 from the UVs of
# skM1_jesse{Male,Female}_{torso,armLeft,armRight,legs,handLeftDefault,
# handRightDefault}.d3dmesh (same rasterizer as the head maps):
# atlas pixel -> Java texel by 3D position within each part's box,
# faces classified by dominant normal. Replaces the old rectangle-fit
# body jobs (which misplaced asymmetric layers like skirts/sleeves).
BODY_MAP_B64 = (
    "syAnMLQgJzG1ICcytiAnMrcgJzO4ICc8uSAnProgJz+7ICszvCArMr0gKzG+ICswMyEmMDQhJjE1"
    "ISYyNiEmMjchJjM4ISY8OSEmPjohJj87ISozPCEqMj0hKjE+ISowsyElMLQhJTG1ISUytiElMrch"
    "JTO4ISU8uSElProhJT+7ISkzvCEpMr0hKTG+ISkwMyIkMDQiJDE1IiQyNiIkMjciJDM4IiQ8OSIk"
    "PjoiJD87IigzPCIoMj0iKDE+IigwuCIjPLkiIz66IiM/OCMiPDkjIj46IyI/uCMhPLkjIT26IyE/"
    "OCQgPDkkID06JCA/ryQwH7AkMB6xJDAcuCQvPLkkLz26JC8/LyUxHzAlMR4xJTEcOCUuPDklLj06"
    "JS4/ryUyH7AlMh2xJTIcuCUtPLklLT26JS0/LyYzHzAmMx0xJjMcOCYsPDkmLD06Jiw/ryY0H7Am"
    "NB2xJjQcuCYrPLkmKz26Jis/Lyc1HzAnNR0xJzUcOCcqPDknKj06Jyo/ryc2H7AnNh2xJzYcuCcp"
    "PLknKT26Jyk/Lyg3HzAoNx0xKDccOCgoPDkoKD46KCg/rygoH7AoKB2xKCgcLykpHzApKR0xKSkc"
    "rykqH7ApKh6xKSocLyorHzAqKx4xKiscqyozEKwqMxGtKjMSriozE68qLB+wKiwesSosHLIqLxOz"
    "Ki8StCovErUqLxG2Ki8QKysyECwrMhEtKzISLisyEy8rLR8wKy0eMSstHDIrLhMzKy4SNCsuEjUr"
    "LhE2Ky4QqysxEKwrMRGtKzESrisxE68rLh+wKy4esSsuHLIrLROzKy0StCstErUrLRG2Ky0Quysr"
    "M7wrKzK9KysxvisrMCssMBAsLDARLSwwEi4sMBMvLC8fMCwvHjEsLxwyLCwTMywsEjQsLBI1LCwR"
    "NiwsEDssKjM8LCoyPSwqMT4sKjC7LCkzvCwpMr0sKTG+LCkwOy0oMzwtKDI9LSgxPi0oMKUtMxOm"
    "LTITpy0xE6gtMBOvLS8+sC0uPrEtLT6yLSw+sy0rPrQtKj61LSk+ti0oPrctJz64LSY+uS0lProt"
    "JD67LSM+vC0iPr0tIT6+LSA+JS4zEiYuMhInLjESKC4wEi8uLzwwLi48MS4tPDIuLDwzLis8NC4q"
    "PDUuKTw2Lig8Ny4nPDguJjw5LiU8Oi4kPDsuIzw8LiI8PS4hPD4uIDylLjMRpi4yEacuMRGoLjAR"
    "ry4vO7AuLjuxLi07si4sO7MuKzu0Lio7tS4pO7YuKDu3Lic7uC4mO7kuJTu6LiQ7uy4jO7wuIju9"
    "LiE7vi4gOyUvMxAmLzIQJy8xECgvMBAvLy86MC8uOjEvLToyLyw6My8rOjQvKjo1Lyk6Ni8oOjcv"
    "Jzo4LyY6OS8lOjovJDo7LyM6PC8iOj0vITo+LyA6mS8zHpovMh6bLzEenC8wHp0vLx6eLy4eny8t"
    "HqAvLB6hLyseoi8qHqMvKR6kLygepS83HqYvNh6nLzUeqC80Hq8vLzmwLy45sS8tObIvLDmzLys5"
    "tC8qObUvKTm2Lyg5ty8nObgvJjm5LyU5ui8kObsvIzm8LyI5vS8hOb4vIDkZMDMcGjAyHBswMRwc"
    "MDAcHTAvHB4wLhwfMC0cIDAsHCEwKxwiMCocIzApHCQwKBwlMDccJjA2HCcwNRwoMDQcLzAvNzAw"
    "LjcxMC03MjAsNzMwKzc0MCo3NTApNzYwKDc3MCc3ODAmNzkwJTc6MCQ3OzAjNzwwIjc9MCE3PjAg"
    "N5kwMxuaMDIbmzAxG5wwMBudMC8bnjAuG58wLRugMCwboTArG6IwKhujMCkbpDAoG6UwNxumMDYb"
    "pzA1G6gwNBuvMC82sDAuNrEwLTayMCw2szArNrQwKja1MCk2tjAoNrcwJza4MCY2uTAlNrowJDa7"
    "MCM2vDAiNr0wITa+MCA2GTEzGhoxMhobMTEaHDEwGh0xLxoeMS4aHzEtGiAxLBohMSsaIjEqGiMx"
    "KRokMSgaJTE3GiYxNhonMTUaKDE0Gi8xLzUwMS41MTEtNTIxLDUzMSs1NDEqNTUxKTU2MSg1NzEn"
    "NTgxJjU5MSU1OjEkNTsxIzU8MSI1PTEhNT4xIDWZMTMZmjEyGZsxMRmcMTAZnTEvGZ4xLhmfMS0Z"
    "oDEsGaExKxmiMSoZozEpGaQxKBmlMTcZpjE2GacxNRmoMTQZrzEvNLAxLjSxMS00sjEsNLMxKzS0"
    "MSo0tTEpNLYxKDS3MSc0uDEmNLkxJTS6MSQ0uzEjNLwxIjS9MSE0vjEgNBkyMxcaMjIXGzIxFxwy"
    "MBcdMi8XHjIuFx8yLRcgMiwXITIrFyIyKhcjMikXJDIoFyUyNxcmMjYXJzI1FygyNBc7MiQzPDIk"
    "Mj0yJDE+MiQwmTIzFpoyMhabMjEWnDIwFp0yLxaeMi4WnzItFqAyLBahMisWojIqFqMyKRakMigW"
    "pTI3FqYyNhanMjUWqDI0FrsyJTO8MiUyvTIlMb4yJTAZMzMVGjMyFRszMRUcMzAVHTMvFR4zLhUf"
    "My0VIDMsFSEzKxUiMyoVIzMpFSQzKBUlMzcVJjM2FSczNRUoMzQVKjMHEyszBxIsMwcRLTMHEDMz"
    "FzA0MxYwNTMVMDYzFDA7MyYzPDMmMj0zJjE+MyYwmTMzFJozMhSbMzEUnDMwFJ0zLxSeMy4UnzMt"
    "FKAzLBShMysUojMqFKMzKRSkMygUpTM3FKYzNhSnMzUUqDM0FKozBhOrMwYSrDMGEa0zBhCzMxcx"
    "tDMWMbUzFTG2MxQxuzMnM7wzJzK9MycxvjMnMBk0LBAaNCwRGzQsEhw0LBMqNAUTKzQFEiw0BREt"
    "NAUQMzQXMjQ0FjI1NBUyNjQUMpk0LRCaNC0RmzQtEpw0LROqNAQTqzQEEqw0BBGtNAQQszQXM7Q0"
    "FjO1NBUztjQUMxk1LhAaNS4RGzUuEhw1LhMeNQwUHzUNFCA1DhQhNQ8UIjUAFCM1ARQkNQIUJTUD"
    "FCY1BBQnNQUUKDUGFCk1BxQqNQgUKzUJFCw1ChQtNQsULzUQNDA1ETQxNRI0MjUTNDM1FDQ0NRU0"
    "NTUWNDY1FzQ3NRg0ODUZNDk1GjQ6NRs0OzUcNDw1HTQ9NR40PjUfNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUvEJo1LxGbNS8SnDUvE541DBSfNQ0UoDUOFKE1DxSiNQAUozUBFKQ1"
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
    "syAnMLQgJzG1ICcytiAnMrcgJzO4ICc8uSAnProgJz+7ICszvCArMr0gKzG+ICswMyEmMDQhJjE1"
    "ISYyNiEmMjchJjM4ISY8OSEmPjohJj87ISozPCEqMj0hKjE+ISowsyElMLQhJTG1ISUytiElMrch"
    "JTO4ISU8uSElProhJT+7ISkzvCEpMr0hKTG+ISkwMyIkMDQiJDE1IiQyNiIkMjciJDM4IiQ8OSIk"
    "PjoiJD87IigzPCIoMj0iKDE+IigwuCIjPLkiIz66IiM/OCMiPDkjIj46IyI/uCMhPLkjIT26IyE/"
    "OCQgPDkkID06JCA/ryQwH7AkMB6xJDAcuCQvPLkkLz26JC8/LyUxHzAlMR4xJTEcOCUuPDklLj06"
    "JS4/ryUyH7AlMh2xJTIcuCUtPLklLT26JS0/LyYzHzAmMx0xJjMcOCYsPDkmLD06Jiw/ryY0H7Am"
    "NB2xJjQcuCYrPLkmKz26Jis/Lyc1HzAnNR0xJzUcOCcqPDknKj06Jyo/ryc2H7AnNh2xJzYcuCcp"
    "PLknKT26Jyk/Lyg3HzAoNx0xKDccOCgoPDkoKD46KCg/rygoH7AoKB2xKCgcLykpHzApKR0xKSkc"
    "rykqH7ApKh6xKSocLyorHzAqKx4xKiscqyozEKwqMxGtKjMSriozE68qLB+wKiwesSosHLIqLxOz"
    "Ki8StCovErUqLxG2Ki8QKysyECwrMhEtKzISLisyEy8rLR8wKy0eMSstHDIrLhMzKy4SNCsuEjUr"
    "LhE2Ky4QqysxEKwrMRGtKzESrisxE68rLh+wKy4esSsuHLIrLROzKy0StCstErUrLRG2Ky0Quysr"
    "M7wrKzK9KysxvisrMCssMBAsLDARLSwwEi4sMBMvLC8fMCwvHjEsLxwyLCwTMywsEjQsLBI1LCwR"
    "NiwsEDssKjM8LCoyPSwqMT4sKjC7LCkzvCwpMr0sKTG+LCkwOy0oMzwtKDI9LSgxPi0oMKUtMxOm"
    "LTITpy0xE6gtMBOvLS8+sC0uPrEtLT6yLSw+sy0rPrQtKj61LSk+ti0oPrctJz64LSY+uS0lProt"
    "JD67LSM+vC0iPr0tIT6+LSA+JS4zEiYuMhInLjESKC4wEi8uLzwwLi48MS4tPDIuLDwzLis8NC4q"
    "PDUuKTw2Lig8Ny4nPDguJjw5LiU8Oi4kPDsuIzw8LiI8PS4hPD4uIDylLjMRpi4yEacuMRGoLjAR"
    "ry4vO7AuLjuxLi07si4sO7MuKzu0Lio7tS4pO7YuKDu3Lic7uC4mO7kuJTu6LiQ7uy4jO7wuIju9"
    "LiE7vi4gOyUvMxAmLzIQJy8xECgvMBAvLy86MC8uOjEvLToyLyw6My8rOjQvKjo1Lyk6Ni8oOjcv"
    "Jzo4LyY6OS8lOjovJDo7LyM6PC8iOj0vITo+LyA6mS8zHpovMh6bLzEenC8wHp0vLx6eLy4eny8t"
    "HqAvLB6hLyseoi8qHqMvKR6kLygepS83HqYvNh6nLzUeqC80Hq8vLziwLy44sS8tOLIvLDizLys4"
    "tC8qOLUvKTi2Lyg4ty8nOLgvJji5LyU4ui8kOLsvIzi8LyI4vS8hOL4vIDgZMDMcGjAyHBswMRwc"
    "MDAcHTAvHB4wLhwfMC0cIDAsHCEwKxwiMCocIzApHCQwKBwlMDccJjA2HCcwNRwoMDQcLzAvNjAw"
    "LjYxMC02MjAsNjMwKzY0MCo2NTApNjYwKDY3MCc2ODAmNjkwJTY6MCQ2OzAjNjwwIjY9MCE2PjAg"
    "NpkwMxuaMDIbmzAxG5wwMBudMC8bnjAuG58wLRugMCwboTArG6IwKhujMCkbpDAoG6UwNxumMDYb"
    "pzA1G6gwNBuvMC81sDAuNbEwLTWyMCw1szArNbQwKjW1MCk1tjAoNbcwJzW4MCY1uTAlNbowJDW7"
    "MCM1vDAiNb0wITW+MCA1GTEzGhoxMhobMTEaHDEwGh0xLxoeMS4aHzEtGiAxLBohMSsaIjEqGiMx"
    "KRokMSgaJTE3GiYxNhonMTUaKDE0Gi8xLzQwMS40MTEtNDIxLDQzMSs0NDEqNDUxKTQ2MSg0NzEn"
    "NDgxJjQ5MSU0OjEkNDsxIzQ8MSI0PTEhND4xIDSZMTMYmjEyGJsxMRicMTAYnTEvGJ4xLhifMS0Y"
    "oDEsGKExKxiiMSoYozEpGKQxKBilMTcYpjE2GKcxNRioMTQYrzEvNLAxLjSxMS00sjEsNLMxKzS0"
    "MSo0tTEpNLYxKDS3MSc0uDEmNLkxJTS6MSQ0uzEjNLwxIjS9MSE0vjEgNBkyMxYaMjIWGzIxFhwy"
    "MBYdMi8WHjIuFh8yLRYgMiwWITIrFiIyKhYjMikWJDIoFiUyNxYmMjYWJzI1FigyNBY7MiQzPDIk"
    "Mj0yJDE+MiQwmTIzFZoyMhWbMjEVnDIwFZ0yLxWeMi4VnzItFaAyLBWhMisVojIqFaMyKRWkMigV"
    "pTI3FaYyNhWnMjUVqDI0FbsyJTO8MiUyvTIlMb4yJTAZMzMUGjMyFBszMRQcMzAUHTMvFB4zLhQf"
    "My0UIDMsFCEzKxQiMyoUIzMpFCQzKBQlMzcUJjM2FCczNRQoMzQUKjMHEyszBxIsMwcRLTMHEDMz"
    "FzA0MxYwNTMVMDYzFDA7MyYzPDMmMj0zJjE+MyYwmTMzFJozMhSbMzEUnDMwFJ0zLxSeMy4UnzMt"
    "FKAzLBShMysUojMqFKMzKRSkMygUpTM3FKYzNhSnMzUUqDM0FKozBhOrMwYSrDMGEa0zBhCzMxcx"
    "tDMWMbUzFTG2MxQxuzMnM7wzJzK9MycxvjMnMBk0LBAaNCwRGzQsEhw0LBMqNAUTKzQFEiw0BREt"
    "NAUQMzQXMjQ0FjI1NBUyNjQUMpk0LRCaNC0RmzQtEpw0LROqNAQTqzQEEqw0BBGtNAQQszQXM7Q0"
    "FjO1NBUztjQUMxk1LhAaNS4RGzUuEhw1LhMeNQwUHzUNFCA1DhQhNQ8UIjUAFCM1ARQkNQIUJTUD"
    "FCY1BBQnNQUUKDUGFCk1BxQqNQgUKzUJFCw1ChQtNQsULzUQNDA1ETQxNRI0MjUTNDM1FDQ0NRU0"
    "NTUWNDY1FzQ3NRg0ODUZNDk1GjQ6NRs0OzUcNDw1HTQ9NR40PjUfNIU1GxCGNRoQhzUZEIg1GBCJ"
    "NRcQijUWEIs1FRCMNRQQmTUvEJo1LxGbNS8SnDUvE541DBSfNQ0UoDUOFKE1DxSiNQAUozUBFKQ1"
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


def convert(tex: bytes, skin: bytes, sw: int, head_map_b64: str, sex: str, apply_head: bool = True) -> bytes:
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
    raw = base64.b64decode(head_map_b64) if apply_head else b''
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


def build_mod(jobs, game: Path, out_dir: Path, name: str, no_head: bool, base_mod_dir=None) -> list:
    """Convert [(target, skin_path), ...] into a mod folder. Returns slot lines."""
    archives_dir = game / "archives"
    base_archive = archives_dir / ARCHIVES[0]
    if not base_archive.exists():
        raise SystemExit(f"error: {base_archive} not found - is that the game folder?")

    replacements = {}
    slot_lines = []
    templates = {}
    with Archive.open(base_archive) as a:
        for tgt, skin_path in jobs:
            texture, sex, portrait = TARGETS[tgt]
            if texture not in templates:
                templates[texture] = a.read(texture)
            skin, w, h = read_png_rgba(skin_path)
            if (w, h) != (64, 64):
                raise SystemExit(f"error: {skin_path}: expected a 64x64 modern Java skin, got {w}x{h}. "
                                 "Old 64x32 skins are not supported yet - download the 64x64 version "
                                 "from your skin site.")
            head_map = FEMALE_HEAD_MAP_B64 if sex == "female" else HEAD_MAP_B64
            replacements[texture] = convert(templates[texture], skin, w, head_map, sex,
                                            apply_head=not no_head)
            slot_lines.append(f"{tgt}: {skin_path.name}")
            print(f"converted {skin_path.name} -> {texture} ({portrait})")

    # Merge mode: rebuild on top of a previous conversion's archives so
    # slots not in this run keep their already-converted skins.
    skin_slots = {}
    src_archives = archives_dir
    if base_mod_dir is not None:
        base_mod_dir = Path(base_mod_dir)
        prev_manifest_path = base_mod_dir / "manifest.json"
        if prev_manifest_path.exists():
            try:
                prev = json.loads(prev_manifest_path.read_text())
                if isinstance(prev.get("skin_slots"), dict):
                    skin_slots.update(prev["skin_slots"])
            except Exception:
                pass
        src_archives = base_mod_dir / "files" / "archives"
        if not (src_archives / ARCHIVES[0]).exists():
            raise SystemExit(f"error: {src_archives} not found - is that a previous skin-import mod?")
    for tgt, skin_path in jobs:
        skin_slots[tgt] = skin_path.name
    slot_lines = [f"{tgt}: {skin_slots[tgt]}" for tgt in TARGETS if tgt in skin_slots]

    files_dir = out_dir / "files" / "archives"
    files_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for arc_name in ARCHIVES:
        src = src_archives / arc_name
        if not src.exists():
            raise SystemExit(f"error: {src} missing from your game archives")
        with Archive.open(src) as a:
            settings = a.settings()
            entries = [(n, replacements.get(n, a.read(n))) for n in a.names()]
        dst = files_dir / arc_name
        Archive.create(dst, entries, **settings)
        with Archive.open(dst) as a:
            for entry_name, data in replacements.items():
                if entry_name in a.names():
                    assert a.read(entry_name) == data, (arc_name, entry_name)
        files[f"archives/{arc_name}"] = f"files/archives/{arc_name}"
        print(f"  rebuilt {arc_name}")

    manifest = {
        "id": "skin.java-import",
        "name": name,
        "version": "1.0.0",
        "description": "Java skins worn by Jesse per slot (" + "; ".join(slot_lines) +
                       "): body, face and hair mapped from your skins. Generated "
                       "locally from your own game files.",
        "api": 1,
        "games": ["minecraft-story-mode:s1"],
        "skin_slots": skin_slots,
        "files": files,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=4) + "\n")
    return slot_lines, files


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
    ap.add_argument("--no-head", action="store_true",
                    help="leave Jesse's head/face/hair texture untouched (body only)")
    ap.add_argument("--merge-from", default=None, metavar="MODDIR",
                    help="keep slots already converted in this existing mod folder, overwrite only the slots given")
    ap.add_argument("--also", action="append", default=[], metavar="TARGET=SKIN.png",
                    help="add another slot with its own skin (repeatable), e.g. --also female-a=skin2.png")
    args = ap.parse_args()

    game = Path(args.game_dir)
    if args.female:
        args.target = "female-a"
    jobs = [(args.target, Path(args.skin))]
    for spec in args.also:
        if "=" not in spec:
            raise SystemExit(f"error: --also expects TARGET=SKIN.png, got {spec!r}")
        tgt, skin_file = spec.split("=", 1)
        if tgt not in TARGETS:
            raise SystemExit(f"error: unknown --also target {tgt!r} (choose from {', '.join(TARGETS)})")
        jobs.append((tgt, Path(skin_file)))
    seen_targets = set()
    for tgt, _ in jobs:
        if tgt in seen_targets:
            raise SystemExit(f"error: target {tgt} given twice - each slot takes one skin")
        seen_targets.add(tgt)

    out_dir = Path(args.out) if args.out else Path("skin-import")
    slot_lines, files = build_mod(jobs, game, out_dir, args.name, args.no_head, base_mod_dir=args.merge_from)
    print(f"\nDone: mod folder written to {out_dir.resolve()}")
    print(f"Next: move the '{out_dir.name}' folder into your game's mods/ folder, "
          f"launch the game, and pick each appearance.")
    for tgt in seen_targets:
        print(f"  {tgt}: pick the {TARGETS[tgt][2]}")
    print("Note: hair comes from your skin's overlay (second) layer - "
          "if your editor shows a hat/hair layer, that's the one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
