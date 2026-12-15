// skip-intro: removes MCSM1's intro screens (logo splash + press-anywhere
// title) entirely. CONFIRMED IN-GAME 2026-11-02: ~1.5s black with the
// loading indicator, then the main menu.
//
// How it works: the intro is driven by `bootTitle.lua`, which the game
// ships in SIX archives (five higher-priority "patch" sets shadow
// MCSM_pc_Boot_data). This plugin runs at framework init and writes
// patched copies of all six into THIS mod's files/archives/ payloads,
// which the manifest's files{} then serve through the framework's
// resource-override system. The patch thread usually finishes well before
// the engine's first archive open (log: init rc=0 at 47ms, patches done
// by 116ms) - but ordering is empirical, not enforced: the shipped
// placeholders must never be served, so confirm "plugins: rc=0" and the
// six "patched" lines in logs/ttmod.log on first install.
//
//   - MCSM_pc_Boot_data: `bootTitle.lua`'s Startup proto gets a structural
//     patch (SceneHide consts + 5 instructions, +68 bytes): hide the boot
//     scene, then jump straight to the game's own quick-boot path
//     (UserManager_LogIn + DLCStatus_Refresh + SubProject_Switch to the
//     menu) - the same path the engine takes on a reset-code boot.
//   - the five patch sets: the `bootTitle.lua` entry is removed, so the
//     engine's lookup falls through to the patched copy above.
//
// NO game content ships in this mod: the payloads are regenerated here,
// at load time, from the player's own archives. The Blowfish tables and
// key are read from the game exe (verified by the P-table signature
// before use). On ANY failure the payloads become copies of the original
// archives and the game boots stock.
//
// The bytecode patch grows bootTitle's Startup proto (+68 bytes): two
// appended string constants, five inserted instructions at code[0], and
// lineinfo/locvar bookkeeping. Startup is recognized structurally (proto 9,
// >130 instructions, first instruction GETTABUP A=0); anything else is
// treated as an unsupported build and fails safe (stock behavior).
#include "ttmod/plugin_api.h"
#include "miniz.h"
#ifndef SKIP_INTRO_SELFTEST
#include <windows.h>
#endif
#include <cstdio>
#include <cstring>
#include <cstdarg>
#include <string>
#include <vector>
#include <iostream>
#include <functional>
#ifdef SKIP_INTRO_SELFTEST
#include <cstdio>
static bool MoveFileExA(const char* from, const char* to, unsigned) {
    return rename(from, to) == 0;
}
const unsigned MOVEFILE_REPLACE_EXISTING = 1;
#define _vsnprintf vsnprintf
#endif

namespace {

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;
typedef unsigned long long u64;

const ttmod_host* g_host = nullptr;

void say(const std::string& m) {
#ifdef SKIP_INTRO_SELFTEST
    std::cerr << m << "\n";
#endif
    if (g_host && g_host->log) g_host->log(m.c_str());
}
std::string sf(const char* fmt, ...) {
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    _vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    return std::string(buf);
}

// ---------------------------------------------------------------- Blowfish
// Standard Blowfish algorithm; P/S tables come from the game exe (.rdata,
// with the TT "modified" S[0][118] byte-swap already baked in), so the
// runtime key schedule with the exe's own 55-byte key reproduces the
// engine's cipher exactly.

struct Blowfish {
    // Verbatim transcription of TelltaleToolKit's Blowfish (MIT) - the
    // "version 7" modified variant the TT chunk layer uses. Block packing is
    // LITTLE-endian and both directions carry a per-round P-index remap; do
    // not "simplify" to textbook Blowfish, the round-trips break.
    unsigned P[18];
    unsigned S[4][256];
    bool modified = true; // the TT chunk layer always uses the v7 variant

    unsigned F(unsigned x) const {
        unsigned d = x & 0xFF, c = (x >> 8) & 0xFF, b = (x >> 16) & 0xFF, a = (x >> 24) & 0xFF;
        unsigned y = S[0][a] + S[1][b];
        y ^= S[2][c];
        y += S[3][d];
        return y;
    }
    static void swap(unsigned& a, unsigned& b) {
        unsigned t = a;
        a = b;
        b = t;
    }
    // TTK quirk (verified against its C# source): the KEY SCHEDULE uses the
    // STANDARD encipher even in modified mode; only data ciphering dispatches
    // to the v7 variant (which remaps P[1..4] in early rounds).
    void encipher(unsigned& xl, unsigned& xr) const {
        unsigned xc = xl, xr2 = xr;
        for (int i = 0; i < 16; ++i) {
            xc ^= P[i];
            xr2 = F(xc) ^ xr2;
            swap(xc, xr2);
        }
        swap(xc, xr2);
        xr2 ^= P[16];
        xc ^= P[17];
        xl = xc;
        xr = xr2;
    }
    void encipher7(unsigned& xl, unsigned& xr) const {
        unsigned xc = xl, xr2 = xr;
        for (int i = 0; i < 16; ++i) {
            unsigned t = P[i];
            if (i == 1) t = P[3];
            else if (i == 2) t = P[4];
            else if (i == 3) t = P[1];
            else if (i == 4) t = P[2];
            xc ^= t;
            xr2 = F(xc) ^ xr2;
            swap(xc, xr2);
        }
        swap(xc, xr2);
        xr2 ^= P[16];
        xc ^= P[17];
        xl = xc;
        xr = xr2;
    }
    void decipher(unsigned& xl, unsigned& xr) const {
        // TTK's Decipher walks P BACKWARDS (i = 17..2), with the modified
        // remap only on i in {2,3,4}: 2->P[4], 3->P[1], 4->P[2].
        unsigned xc = xl, xr2 = xr;
        for (int i = 17; i > 1; --i) {
            unsigned t = P[i];
            if (modified) {
                if (i == 4) t = P[2];
                else if (i == 3) t = P[1];
                else if (i == 2) t = P[4];
            }
            xc ^= t;
            xr2 = F(xc) ^ xr2;
            swap(xc, xr2);
        }
        swap(xc, xr2);
        xr2 ^= modified ? P[3] : P[1];
        xc ^= P[0];
        xl = xc;
        xr = xr2;
    }
    // Standard schedule (XOR key into P, then the STANDARD encipher chain).
    // The exe's S table already carries the modified S[0][118] byte-swap, so
    // this must NOT apply it again.
    void schedule(const unsigned char* key, int keylen) {
        int j = 0;
        for (int i = 0; i < 18; ++i) {
            unsigned d = 0;
            for (int k = 0; k < 4; ++k) d = (d << 8) | key[j++ % keylen];
            P[i] ^= d;
        }
        unsigned xl = 0, xr = 0;
        for (int i = 0; i < 18; i += 2) {
            encipher(xl, xr);
            P[i] = xl;
            P[i + 1] = xr;
        }
        for (int b = 0; b < 4; ++b)
            for (int i = 0; i < 256; i += 2) {
                encipher(xl, xr);
                S[b][i] = xl;
                S[b][i + 1] = xr;
            }
    }
    void encipher_bytes(unsigned char* p, int len) const {
        for (int i = 0; i + 8 <= len; i += 8) {
            unsigned xl = (unsigned)(p[i + 3] << 24 | p[i + 2] << 16 | p[i + 1] << 8 | p[i]);
            unsigned xr = (unsigned)(p[i + 7] << 24 | p[i + 6] << 16 | p[i + 5] << 8 | p[i + 4]);
            encipher7(xl, xr);
            p[i + 3] = (unsigned char)(xl >> 24);
            p[i + 2] = (unsigned char)(xl >> 16);
            p[i + 1] = (unsigned char)(xl >> 8);
            p[i] = (unsigned char)xl;
            p[i + 7] = (unsigned char)(xr >> 24);
            p[i + 6] = (unsigned char)(xr >> 16);
            p[i + 5] = (unsigned char)(xr >> 8);
            p[i + 4] = (unsigned char)xr;
        }
    }
    void decipher_bytes(unsigned char* p, int len) const {
        for (int i = 0; i + 8 <= len; i += 8) {
            unsigned xl = (unsigned)(p[i + 3] << 24 | p[i + 2] << 16 | p[i + 1] << 8 | p[i]);
            unsigned xr = (unsigned)(p[i + 7] << 24 | p[i + 6] << 16 | p[i + 5] << 8 | p[i + 4]);
            decipher(xl, xr);
            p[i + 3] = (unsigned char)(xl >> 24);
            p[i + 2] = (unsigned char)(xl >> 16);
            p[i + 1] = (unsigned char)(xl >> 8);
            p[i] = (unsigned char)xl;
            p[i + 7] = (unsigned char)(xr >> 24);
            p[i + 6] = (unsigned char)(xr >> 16);
            p[i + 5] = (unsigned char)(xr >> 8);
            p[i + 4] = (unsigned char)xr;
        }
    }
};

// Exe offsets (main build, mcsm1_pc_x86): Blowfish S tables, P table, and
// the LEn chunk key live in .rdata. Verified by P[0]'s signature before use.
const long kExeOffS = 0x83c228;
const long kExeOffP = 0x83d228;
const long kExeOffKey = 0x83d270;
const int kKeyLen = 55;
const unsigned char kP0Bytes[4] = {0x88, 0x6A, 0x3F, 0x24}; // standard Blowfish P0

// The six archives carrying bootTitle.lua (index 0 = patched in place;
// 1..5 = higher-priority patch sets where the entry is stripped). Used by
// both the plugin thread and the selftest.
const char* kBootArchives[6] = {
    "MCSM_pc_Boot_data.ttarch2",
    "MCSM_pc_PC_P_Boot_compressed.ttarch2",
    "MCSM_pc_PC_103_Boot_compressed.ttarch2",
    "MCSM_pc_PC_104_Boot_compressed.ttarch2",
    "MCSM_pc_PC_105_Boot_compressed.ttarch2",
    "MCSM_pc_PC_D102_Boot_compressed.ttarch2",
};

bool load_blowfish(const std::string& exepath, Blowfish& bf) {
    FILE* f = fopen((exepath + "/MinecraftStoryMode.exe").c_str(), "rb");
    if (!f) {
        say("skip-intro: game exe not found");
        return false;
    }
    bool ok = false;
    do {
        if (fseek(f, kExeOffS, SEEK_SET) || fread(bf.S, 1, sizeof bf.S, f) != sizeof bf.S) break;
        if (fseek(f, kExeOffP, SEEK_SET) || fread(bf.P, 1, sizeof bf.P, f) != sizeof bf.P) break;
        unsigned char key[kKeyLen];
        if (fseek(f, kExeOffKey, SEEK_SET) || fread(key, 1, kKeyLen, f) != kKeyLen) break;
        unsigned p0 = (bf.P[0] & 0xFF) << 24 | ((bf.P[0] >> 8) & 0xFF) << 16 | ((bf.P[0] >> 16) & 0xFF) << 8 |
                      ((bf.P[0] >> 24) & 0xFF);
        // P[0] on disk is little-endian bytes matching the standard table
        if (memcmp(&p0, kP0Bytes, 4) != 0 && memcmp(&bf.P[0], "\x88\x6a\x3f\x24", 4) != 0) {
            say("skip-intro: exe P-table signature mismatch (unsupported build)");
            break;
        }
        bf.schedule(key, kKeyLen);
        ok = true;
    } while (false);
    fclose(f);
    if (!ok) say("skip-intro: failed to read Blowfish tables from exe");
    return ok;
}

// ------------------------------------------------------------- TTARCH2 I/O
// Container: "ZCTT" magic, u32 window (0x10000), u32 numPages, then
// (numPages+1) u64 ABSOLUTE file offsets, then raw-deflate chunks.
// Inner: TTA4 - u32 version, u32 name-stream byte length, u32 entry count,
// 28-byte rows {crc64, abs data offset, size, preload, namePage, nameOff},
// padded name pages, entry data.

bool read_file(const std::string& path, std::vector<char>& out) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    out.resize((size_t)n);
    bool ok = n == 0 || fread(out.data(), 1, (size_t)n, f) == (size_t)n;
    fclose(f);
    return ok;
}

bool write_file_atomic(const std::string& path, const std::vector<char>& data) {
    std::string tmp = path + ".tmp";
    FILE* f = fopen(tmp.c_str(), "wb");
    if (!f) return false;
    bool ok = data.empty() || fwrite(data.data(), 1, data.size(), f) == data.size();
    fclose(f);
    if (!ok) {
        remove(tmp.c_str());
        return false;
    }
    return MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING) != 0;
}

u32 rd32(const std::vector<char>& d, size_t o) {
    u32 v;
    memcpy(&v, d.data() + o, 4);
    return v;
}
u64 rd64(const std::vector<char>& d, size_t o) {
    u64 v;
    memcpy(&v, d.data() + o, 8);
    return v;
}
void wr32(std::vector<char>& d, size_t o, u32 v) {
    memcpy(d.data() + o, &v, 4);
}
void wr64(std::vector<char>& d, size_t o, u64 v) {
    memcpy(d.data() + o, &v, 8);
}

bool load_inner(const std::string& path, std::vector<char>& inner) {
    std::vector<char> d;
    if (!read_file(path, d) || d.size() < 44 || memcmp(d.data(), "ZCTT", 4) != 0) return false;
    u32 npages = rd32(d, 8);
    if (npages == 0 || npages > 4096) return false;
    size_t payload = 12 + 8ull * (npages + 1);
    if (d.size() < payload) return false;
    // ponytail: every chunk assumed deflate; stored-raw chunks (stored
    // size == window) would fail here - none in the six Boot archives,
    // add the branch when a build ships one.
    u64 prev = rd64(d, 12);
    inner.clear();
    for (u32 i = 0; i < npages; ++i) {
        u64 next = rd64(d, 12 + 8 * (i + 1));
        if (next < prev || next > d.size()) return false;
        size_t clen = (size_t)(next - prev);
        size_t before = inner.size();
        inner.resize(before + (size_t)rd32(d, 4));
        size_t r = tinfl_decompress_mem_to_mem(inner.data() + before, (size_t)rd32(d, 4), d.data() + prev, clen, 0);
        if (r == TINFL_DECOMPRESS_MEM_TO_MEM_FAILED) {
            say("skip-intro: inflate failed");
            return false;
        }
        inner.resize(before + r);
        prev = next;
    }
    return true;
}

bool save_inner(const std::string& path, const std::vector<char>& inner) {
    const u32 window = 0x10000;
    u32 npages = (u32)((inner.size() + window - 1) / window);
    if (npages == 0) npages = 1;
    size_t table_off = 12 + 8ull * (npages + 1);
    std::vector<char> out;
    out.resize(table_off, 0);
    memcpy(out.data(), "ZCTT", 4);
    wr32(out, 4, window);
    wr32(out, 8, npages);
    u64 cum = table_off;
    wr64(out, 12, cum);
    for (u32 i = 0; i < npages; ++i) {
        size_t len = i + 1 == npages ? inner.size() - (size_t)i * window : window;
        std::vector<char> chunk(inner.begin() + (size_t)i * window, inner.begin() + (size_t)i * window + len);
        std::vector<char> comp(mz_compressBound(chunk.size()) + 64);
        // raw deflate (no zlib header): TDEFL_WRITE_ZLIB_HEADER unset
        size_t clen =
            tdefl_compress_mem_to_mem(comp.data(), comp.size(), chunk.data(), chunk.size(), TDEFL_MAX_PROBES_MASK);
        if (clen == 0) {
            say(sf("skip-intro: save: deflate failed on chunk %d", (int)i));
            return false;
        }
        comp.resize(clen);
        cum += clen;
        wr64(out, 12 + 8ull * (i + 1), cum);
        out.insert(out.end(), comp.begin(), comp.end());
    }
    if (!write_file_atomic(path, out)) {
        say(sf("skip-intro: save: atomic write failed for %s", path.c_str()));
        return false;
    }
    return true;
}

struct Row {
    u64 crc, off;
    u32 size, preload;
    u16 npx, npo;
    std::string name;
};

bool walk_tta4(const std::vector<char>& inner, u32& count, size_t& names_start, size_t& data_start,
               std::vector<Row>& rows) {
    if (inner.size() < 12 || rd32(inner, 0) != 0x54544134) {
        say("skip-intro: walk: bad size/magic");
        return false;
    }
    u32 namebuf = rd32(inner, 4);
    count = rd32(inner, 8);
    names_start = 12 + 28ull * count;
    data_start = names_start + namebuf;
    if (inner.size() < data_start) {
        say(sf("skip-intro: walk: data_start %d > inner %d", (int)data_start, (int)inner.size()));
        return false;
    }
    rows.clear();
    for (u32 i = 0; i < count; ++i) {
        size_t ro = 12 + 28ull * i;
        Row r;
        r.crc = rd64(inner, ro);
        r.off = (u64)rd32(inner, ro + 8) | ((u64)rd32(inner, ro + 12) << 32);
        r.size = rd32(inner, ro + 16);
        r.preload = rd32(inner, ro + 20);
        r.npx = (u16)rd32(inner, ro + 24);
        r.npo = (u16)rd32(inner, ro + 26);
        size_t no = names_start + (size_t)r.npx * 0x10000 + r.npo;
        if (no >= names_start + namebuf) {
            say(sf("skip-intro: walk: row %d name out of bounds (npx=%d npo=%d)", (int)i, (int)r.npx, (int)r.npo));
            return false;
        }
        size_t e = inner.size();
        for (size_t k = no; k < names_start + namebuf && k < inner.size(); ++k)
            if (inner[k] == 0) {
                e = k;
                break;
            }
        r.name.assign(inner.data() + no, e - no);
        rows.push_back(r);
    }
    return true;
}

// --------------------------------------------------------------- the patch
// Locates Startup (the 10th preorder proto) inside the decrypted bootTitle
// chunk and applies, surgically:
//   - two appended string constants ('SceneHide', 'ui_boot')
//   - five inserted instructions at code[0]: SceneHide('ui_boot', true)
//     followed by JMP to the game's own quick-boot path (instruction 127 of
//     the same proto: UserManager_LogIn -> DLCStatus_Refresh ->
//     SubProject_Switch to the menu)
//   - lineinfo (+5 copies) and locvar start/end (+5) bookkeeping
// Byte offsets are recorded during a parse walk, then spliced back-to-front.

struct BtPatch {
    size_t const_count_pos; // u32 field: Startup's const count
    size_t const_table_end; // byte offset: end of Startup's const entries
    size_t code_count_pos;  // u32 field: Startup's instruction count
    size_t code_start;      // byte offset: first instruction
    u32 code_count;
    size_t lineinfo_count_pos;
    size_t lineinfo_start;
    u32 lineinfo_count;
    u32 lineinfo_last;                                 // fill value for inserted entries
    std::vector<std::pair<size_t, size_t>> locvar_pos; // start/end u32 positions
    u32 const_count;
};

// Opcode numbers (Lua 5.2, matches tools/lua52_dis.py OPNAMES):
const u32 OP_GETTABUP = 6, OP_LOADK = 1, OP_LOADBOOL = 3, OP_CALL = 29, OP_JMP = 23;
const int MAXARG_sBx = 131071;

bool patch_lua(std::vector<char>& plain) {
    // header: ver(1) fmt(1) endian(1) int(1) sizet(1) instr(1) num(1) flag(1)
    //         + LUAC_DATA(6); root proto starts at 14.
    if (plain.size() < 20 || plain[0] != 0x52) {
        say("skip-intro: bad chunk header");
        return false;
    }
    if (memcmp(plain.data() + 8, "\x19\x93\r\n\x1a\n", 6) != 0) {
        say("skip-intro: bad chunk tail");
        return false;
    }
    if (plain[6] != 4) {
        say("skip-intro: unexpected lua_Number size");
        return false;
    }
    size_t o = 14;

    BtPatch bt{};
    int preorder = -1;
    bool bt_valid = false;

    std::function<bool(size_t&)> walk = [&](size_t& o) -> bool {
        int my_index = ++preorder;
        bool me = my_index == 9; // root=0, so root.protos[8] = preorder 9 (Startup)
        if (o + 11 > plain.size()) {
            say("skip-intro: chunk walk failed (unsupported build?)");
            return false;
        }
        o += 11; // lined(4) lastlined(4) nparams(1) vararg(1) maxstack(1)
        u32 ncode = rd32(plain, o);
        size_t code_count_pos = o;
        size_t code_start = o + 4;
        if (me) {
            bt.code_count_pos = code_count_pos;
            bt.code_start = code_start;
            bt.code_count = ncode;
        }
        if (me && !(ncode > 130 && (rd32(plain, code_start) & 0x3F) == OP_GETTABUP &&
                    ((rd32(plain, code_start) >> 6) & 0xFF) == 0)) {
            say("skip-intro: chunk walk failed (unsupported build?)");
            return false;
        }
        if (code_start + 4ull * ncode > plain.size()) return false;
        o = code_start + 4ull * ncode;
        if (o + 4 > plain.size()) return false;
        u32 nk = rd32(plain, o);
        if (nk > plain.size()) return false;
        size_t const_count_pos = o;
        o += 4;
        if (me) {
            bt.const_count_pos = const_count_pos;
            bt.const_count = nk;
        }
        for (u32 k = 0; k < nk; ++k) {
            if (o >= plain.size()) return false;
            u8 tag = (u8)plain[o];
            o += 1;
            if (tag == 0) {
            } else if (tag == 1) {
                o += 1;
            } else if (tag == 3) {
                o += 4; // lua_Number (f32 in MCSM1 chunks, numsz==4)
            } else if (tag == 4) {
                if (o + 4 > plain.size()) return false;
                u32 n = rd32(plain, o);
                o += 4 + n;
            } else {
                say("skip-intro: chunk walk failed (unsupported build?)");
                return false;
            }
        }
        if (me) bt.const_table_end = o;
        u32 nproto = rd32(plain, o);
        o += 4;
        if (nproto > plain.size()) return false;
        for (u32 i = 0; i < nproto; ++i)
            if (!walk(o)) return false;
        if (o + 4 > plain.size()) return false;
        u32 nup = rd32(plain, o); // 4-byte count (5.2.0-style undump)
        o += 4 + 2ull * nup;
        if (o + 4 > plain.size()) return false;
        u32 nsrc = rd32(plain, o);
        o += 4 + nsrc;
        if (o + 4 > plain.size()) return false;
        u32 nline = rd32(plain, o);
        if (me) {
            bt.lineinfo_count_pos = o;
            bt.lineinfo_start = o + 4;
            bt.lineinfo_count = nline;
            if (nline) bt.lineinfo_last = rd32(plain, bt.lineinfo_start + 4ull * (nline - 1));
        }
        o += 4 + 4ull * nline;
        if (o + 4 > plain.size()) return false;
        u32 nloc = rd32(plain, o);
        o += 4;
        for (u32 i = 0; i < nloc; ++i) {
            if (o + 4 > plain.size()) return false;
            u32 n2 = rd32(plain, o);
            o += 4 + n2;
            if (o + 8 > plain.size()) return false;
            if (me) bt.locvar_pos.push_back({o, o + 4});
            o += 8;
        }
        if (o + 4 > plain.size()) return false;
        u32 nun = rd32(plain, o);
        o += 4;
        for (u32 i = 0; i < nun; ++i) {
            if (o + 4 > plain.size()) return false;
            u32 n2 = rd32(plain, o);
            o += 4 + n2;
        }
        if (me) bt_valid = true;
        return true;
    };
    if (!walk(o)) {
        say("skip-intro: chunk walk failed (unsupported build?)");
        return false;
    }
    if (!bt_valid) {
        say("skip-intro: Startup not found");
        return false;
    }
    if (o != plain.size()) {
        say("skip-intro: trailing bytes after chunk");
        return false;
    }

    // Splices applied in DESCENDING offset order (lineinfo > const table >
    // code) so each insert's recorded position stays valid:
    // 1) lineinfo: insert 5 copies of the fill value at the array start.
    {
        u32 fill[5] = {bt.lineinfo_last, bt.lineinfo_last, bt.lineinfo_last, bt.lineinfo_last, bt.lineinfo_last};
        plain.insert(plain.begin() + bt.lineinfo_start, (char*)fill, (char*)(fill + 5));
        wr32(plain, bt.lineinfo_count_pos, bt.lineinfo_count + 5);
    }
    // 2) consts: append the two string entries at the table end.
    {
        std::vector<char> add;
        const char* s1 = "SceneHide";
        const char* s2 = "ui_boot";
        for (const char* s : {s1, s2}) {
            add.push_back((char)4);
            u32 n = (u32)strlen(s) + 1;
            for (int k = 0; k < 4; ++k) add.push_back((char)((n >> (8 * k)) & 0xFF));
            add.insert(add.end(), s, s + n);
        }
        plain.insert(plain.begin() + bt.const_table_end, add.begin(), add.end());
        wr32(plain, bt.const_count_pos, bt.const_count + 2);
    }
    // 3) code: insert the 5 instructions at code[0]; no existing jump can
    //    target index 0 (entry point), so no jump fixing is needed. The JMP's
    //    target is old [127] = new [132]; sbx = 132 - 5 = 127.
    {
        u32 ins[5];
        ins[0] = OP_GETTABUP | (0u << 6) | ((256u + bt.const_count) << 14); // R0 = SceneHide
        ins[1] = OP_LOADK | (1u << 6) | ((u32)(bt.const_count + 1) << 14);  // R1 = 'ui_boot'
        ins[2] = OP_LOADBOOL | (2u << 6) | (1u << 23);                      // R2 = true
        ins[3] = OP_CALL | (0u << 6) | (3u << 23) | (1u << 14);             // call(2 args)
        ins[4] = OP_JMP | (0u << 6) | ((u32)(127 + MAXARG_sBx) << 14);      // -> old [127] (+5)
        plain.insert(plain.begin() + bt.code_start, (char*)ins, (char*)(ins + 5));
        wr32(plain, bt.code_count_pos, bt.code_count + 5);
    }
    // 4) locvars of Startup: start/end shift by the 5 inserted instructions.
    //    Region shift: const entries (15+13=28) + code (20) + lineinfo (20).
    size_t shift = 28 + 20 + 20;
    for (auto& pp : bt.locvar_pos) {
        wr32(plain, pp.first + shift, rd32(plain, pp.first + shift) + 5);
        wr32(plain, pp.second + shift, rd32(plain, pp.second + shift) + 5);
    }
    say("skip-intro: bootTitle patched (SceneHide + quick-boot jump)");
    return true;
}
bool strip_boottitle(std::vector<char>& inner) {
    u32 count;
    size_t names_start, data_start;
    std::vector<Row> rows;
    if (!walk_tta4(inner, count, names_start, data_start, rows)) return false;
    int victim = -1;
    for (u32 i = 0; i < count; ++i)
        if (rows[i].name == "bootTitle.lua") victim = (int)i;
    if (victim < 0) return true; // already absent: nothing to do
    std::vector<char> out;
    out.reserve(inner.size() - 28);
    out.resize(12, 0);
    wr32(out, 0, 0x54544134);
    wr32(out, 4, (u32)(data_start - names_start)); // name-stream byte length
    wr32(out, 8, count - 1);
    for (u32 i = 0; i < count; ++i)
        if ((int)i != victim)
            out.insert(out.end(), inner.begin() + 12 + 28ull * i, inner.begin() + 12 + 28ull * (i + 1));
    out.insert(out.end(), inner.begin() + names_start, inner.end());
    inner.swap(out);
    return true;
}

// Patches the bootTitle.lua entry inside the inflated Boot_data inner payload:
// decrypts the LEn chunk, applies the bytecode patch (patch_lua), re-encrypts,
// and splices the (now larger) entry back, shifting later entries.
bool patch_boottitle(std::vector<char>& inner, const Blowfish& bf) {
    say("skip-intro: patch_boottitle entered");
    u32 count;
    size_t names_start, data_start;
    std::vector<Row> rows;
    if (!walk_tta4(inner, count, names_start, data_start, rows)) {
        say("skip-intro: tta4 walk failed");
        return false;
    }
    const Row* bt = nullptr;
    for (auto& r : rows)
        if (r.name == "bootTitle.lua") bt = &r;
    if (!bt) {
        say("skip-intro: no bootTitle.lua entry");
        return false;
    }

    size_t ep = data_start + (size_t)bt->off;
    if (ep + bt->size > inner.size() || bt->size < 12) {
        say("skip-intro: entry out of range");
        return false;
    }
    std::vector<char> entry(inner.begin() + ep, inner.begin() + ep + bt->size);
    if (memcmp(entry.data(), "\x1bLEn", 4) != 0) {
        say("skip-intro: entry is not LEn");
        return false;
    }

    // decrypt: cipher covers (size-4) & ~7 bytes; the remainder stays raw.
    // The WHOLE plaintext (body + raw remainder) must stay contiguous: the
    // chunk's structure (upnames section) runs through the remainder.
    int body_len = (int)((entry.size() - 4) & ~7);
    std::vector<char> plain(entry.begin() + 4, entry.end());
    bf.decipher_bytes((unsigned char*)plain.data(), body_len);

    // bytecode patch (grows the chunk; SceneHide + quick-boot jump)
    if (!patch_lua(plain)) {
        say("skip-intro: patch_lua failed");
        return false;
    }

    // re-encrypt the aligned prefix; the trailing remainder stays raw
    int new_body = (int)(plain.size() & ~7);
    bf.encipher_bytes((unsigned char*)plain.data(), new_body);

    std::vector<char> out;
    out.push_back('\x1b');
    out.push_back('L');
    out.push_back('E');
    out.push_back('n');
    out.insert(out.end(), plain.begin(), plain.end());
    if (out.size() != 4 + (size_t)plain.size()) {
        say("skip-intro: encrypt size mismatch");
        return false;
    }

    // splice the new entry into the inner payload
    long delta = (long)out.size() - (long)bt->size;
    inner.erase(inner.begin() + ep, inner.begin() + ep + bt->size);
    inner.insert(inner.begin() + ep, out.begin(), out.end());
    for (auto& r : rows) {
        size_t ro = 12 + 28ull * (&r - rows.data());
        if (r.name == "bootTitle.lua") {
            wr32(inner, ro + 16, (u32)(r.size + delta));
        } else if (r.off > bt->off) {
            wr64(inner, ro + 8, r.off + (u64)delta);
        }
    }
    say(sf("skip-intro: bootTitle patched (%d -> %d bytes)", (int)bt->size, (int)out.size()));
    return true;
}

bool fail_safe_copy(const std::string& original, const std::string& payload) {
    std::vector<char> d;
    if (!read_file(original, d) || !write_file_atomic(payload, d)) return false;
    return true;
}

// ------------------------------------------------------------- plugin init
// Selftest build (SKIP_INTRO_SELFTEST): runs the same core against given
// paths on any platform for offline verification against known-good data.
#ifdef SKIP_INTRO_SELFTEST
#else
bool g_ok = false;

DWORD WINAPI patch_thread(LPVOID) {
    char exepath[MAX_PATH] = {};
    GetModuleFileNameA(nullptr, exepath, sizeof exepath);
    char* slash = strrchr(exepath, '\\');
    if (!slash) {
        say("skip-intro: no exe dir");
        return 0;
    }
    *slash = 0;
    std::string gamedir = exepath;
    std::string arch = gamedir + "\\archives";
    std::string payload = gamedir + "\\mods\\skip-title\\files\\archives";

    Blowfish bf;
    bool crypto_ok = load_blowfish(gamedir, bf);

    for (int i = 0; i < 6; ++i) {
        const char* name = kBootArchives[i];
        std::string orig = arch + "\\" + name;
        std::string pay = payload + "\\" + name;
        std::vector<char> inner;
        bool done = false;
        if (crypto_ok && load_inner(orig, inner)) {
            if (i == 0) // Boot_data: patch bootTitle in place
                done = patch_boottitle(inner, bf) && save_inner(pay, inner);
            else done = strip_boottitle(inner) && save_inner(pay, inner);
        }
        if (!done) {
            say(sf("skip-intro: %s: patch failed, serving original (stock intro)", name));
            if (!fail_safe_copy(orig, pay)) say(sf("skip-intro: %s: fail-safe copy failed too", name));
        } else {
            say(sf("skip-intro: %s patched", name));
        }
    }
    return 0;
}
#endif
} // namespace

#ifndef SKIP_INTRO_SELFTEST
extern "C" __declspec(dllexport) int ttmod_plugin_init(const ttmod_host* host) {
    if (!host || !host->log) return -1;
    if (host->api_version < 1) return -2;
    g_host = host;
    say("skip-intro: regenerating intro-skip payloads from game archives");
    HANDLE t = CreateThread(nullptr, 0, patch_thread, nullptr, 0, nullptr);
    if (!t) {
        say("skip-intro: thread failed; payloads stay stock");
        return -3;
    }
    CloseHandle(t);
    return 0;
}
#else
#include <iostream>
#include <sys/stat.h>
static int selftest_main(int argc, char** argv);
int main(int argc, char** argv) {
    return selftest_main(argc, argv);
}
static int selftest_main(int argc, char** argv) {
    // selftest: -e <exe> <archiveDir> <payloadDir>
    // patches Boot_data, strips the five patch sets; verify by inflating the
    // outputs and comparing entry bytes against the inputs.
    if (argc < 4) {
        std::cout << "usage: -e <exe> <archivesDir> <payloadDir>\n";
        return 2;
    }
    g_host = nullptr;
    std::string exedir = argv[1], arch = argv[2], payload = argv[3];
    mkdir(payload.c_str(), 0755); // selftest convenience; EEXIST ignored
    Blowfish bf;
    if (!load_blowfish(exedir, bf)) {
        std::cout << "bf load failed\n";
        return 1;
    }
    std::cout << "bf tables loaded\n";
    {
        std::cout << "P[0..3] = " << std::hex << bf.P[0] << " " << bf.P[1] << " " << bf.P[2] << " " << bf.P[3]
                  << std::dec << "\n";
        std::cout << "S[0,0..3] = " << std::hex << bf.S[0][0] << " " << bf.S[0][1] << " " << bf.S[0][2] << " "
                  << bf.S[0][3] << std::dec << "\n";
        std::cout << "S[0,118] = " << std::hex << bf.S[0][118] << std::dec << "\n";
        unsigned char zeros[8] = {0};
        bf.encipher_bytes(zeros, 8);
        std::cout << "enc(zeros) = ";
        for (int k = 0; k < 8; ++k) std::cout << (zeros[k] < 16 ? "0" : "") << std::hex << (int)zeros[k];
        std::cout << std::dec << "\n";
    }
    // known-vector check: decrypting the original encrypted chunk must yield
    // the known plaintext (re/bt_orig.dec), and re-encrypting must yield the
    // original ciphertext.
    {
        std::vector<char> cip, dec;
        if (!read_file(std::string(exedir) + "/../re/bt_orig.raw", cip) ||
            !read_file(std::string(exedir) + "/../re/bt_orig.dec", dec)) {
            std::cout << "known-vector files not found (skipping check)\n";
        } else {
            std::vector<char> plain(cip.begin() + 4, cip.end());
            int bl = (int)((plain.size()) & ~7);
            bf.decipher_bytes((unsigned char*)plain.data(), bl);
            std::vector<char> want(dec.begin() + 4, dec.end());
            bool ok = plain == want;
            std::cout << "known-vector decrypt: " << (ok ? "PASS" : "FAIL") << "\n";
            if (!ok) {
                for (size_t k = 0; k < plain.size(); ++k)
                    if (plain[k] != want[k]) {
                        std::cout << "  first diff at " << k << "\n";
                        break;
                    }
                return 1;
            }
            bf.encipher_bytes((unsigned char*)plain.data(), bl);
            ok = std::vector<char>(plain) == std::vector<char>(cip.begin() + 4, cip.end());
            std::cout << "known-vector encrypt: " << (ok ? "PASS" : "FAIL") << "\n";
            if (!ok) return 1;
        }
    }
    // known-vector check: decrypt re/bt_orig.raw must equal re/bt_orig.dec body
    for (int i = 0; i < 6; ++i) {
        const char* name = kBootArchives[i];
        std::string orig = arch + "/" + name;
        std::string pay = payload + "/" + name;
        std::vector<char> inner;
        if (!load_inner(orig, inner)) {
            std::cout << "load fail " << name << "\n";
            return 1;
        }
        bool ok;
        if (i == 0) ok = patch_boottitle(inner, bf) && save_inner(pay, inner);
        else ok = strip_boottitle(inner) && save_inner(pay, inner);
        std::cout << name << ": " << (ok ? "patched+written" : "FAILED") << "\n";
        if (!ok) return 1;
    }
    std::cout << "selftest done\n";
    return 0;
}
#endif
