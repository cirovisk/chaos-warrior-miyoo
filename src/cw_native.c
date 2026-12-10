#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <math.h>
#include <time.h>
#include <pthread.h>

#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_NO_HDR
#include "../third_party/stb_image.h"

#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "../third_party/stb_image_write.h"

#define STB_VORBIS_NO_PUSHDATA_API
#include "../third_party/stb_vorbis.c"

#ifdef MIYOO_DEVICE
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <sys/soundcard.h>
#else
#include <SDL.h>
#endif

/* ============================================================================
 * Screen buffer: 816 x 624 RGBA32 (0xAABBGGRR in memory: R,G,B,A bytes)
 * ============================================================================ */
#define CW_W 816
#define CW_H 624
#define AUDIO_SR 44100

static uint8_t g_fb[CW_W * CW_H * 4];
static int g_frame_count = 0;
static int g_quit = 0;
static int g_crt_enabled = 0;

/* Input buttons: 0=up,1=down,2=left,3=right,4=ok,5=cancel,6=menu,7=shift,8=pageup,9=pagedown */
#define BTN_COUNT 10
static uint8_t g_btn_curr[BTN_COUNT];
static int32_t g_btn_hold[BTN_COUNT];
static uint8_t g_miyoo_menu = 0, g_miyoo_select = 0;

/* ============================================================================
 * Surface Type (loaded PNG in RGBA8888)
 * ============================================================================ */
typedef struct {
    PyObject_HEAD
    int width;
    int height;
    uint8_t *pixels; /* RGBA */
} CwSurface;

static void Surface_dealloc(CwSurface *self) {
    free(self->pixels);
    self->pixels = NULL;
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *Surface_get_w(CwSurface *self, void *c) { (void)c; return PyLong_FromLong(self->width); }
static PyObject *Surface_get_h(CwSurface *self, void *c) { (void)c; return PyLong_FromLong(self->height); }

static PyGetSetDef Surface_getset[] = {
    {"width", (getter)Surface_get_w, NULL, NULL, NULL},
    {"height", (getter)Surface_get_h, NULL, NULL, NULL},
    {NULL}
};

static PyTypeObject CwSurfaceType = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "_cw_native.Surface",
    .tp_basicsize = sizeof(CwSurface),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_dealloc = (destructor)Surface_dealloc,
    .tp_getset = Surface_getset,
};

static PyObject *py_load_png(PyObject *self, PyObject *args) {
    const char *path;
    if (!PyArg_ParseTuple(args, "s", &path)) return NULL;
    int w, h, comp;
    unsigned char *px = stbi_load(path, &w, &h, &comp, 4);
    if (!px) {
        Py_RETURN_NONE;
    }
    CwSurface *surf = (CwSurface *)CwSurfaceType.tp_alloc(&CwSurfaceType, 0);
    if (!surf) { stbi_image_free(px); return NULL; }
    surf->width = w;
    surf->height = h;
    surf->pixels = (uint8_t *)malloc((size_t)w * (size_t)h * 4);
    if (!surf->pixels) { stbi_image_free(px); Py_DECREF(surf); return PyErr_NoMemory(); }
    memcpy(surf->pixels, px, (size_t)w * (size_t)h * 4);
    stbi_image_free(px);
    return (PyObject *)surf;
}

/* ============================================================================
 * Fast RGBA32 Blending Primitives
 * ============================================================================ */
static inline void blend_pixel(uint8_t *dst, uint8_t sr, uint8_t sg, uint8_t sb, uint8_t sa) {
    if (sa == 0) return;
    if (sa == 255) {
        dst[0] = sr; dst[1] = sg; dst[2] = sb; dst[3] = 255;
        return;
    }
    uint32_t inv = 255 - sa;
    dst[0] = (uint8_t)((sr * sa + dst[0] * inv) >> 8);
    dst[1] = (uint8_t)((sg * sa + dst[1] * inv) >> 8);
    dst[2] = (uint8_t)((sb * sa + dst[2] * inv) >> 8);
    dst[3] = 255;
}

static void c_fill_rect(int x, int y, int w, int h, uint8_t r, uint8_t g, uint8_t b, uint8_t a) {
    if (a == 0 || w <= 0 || h <= 0) return;
    int x0 = x < 0 ? 0 : x;
    int y0 = y < 0 ? 0 : y;
    int x1 = (x + w) > CW_W ? CW_W : (x + w);
    int y1 = (y + h) > CW_H ? CW_H : (y + h);
    if (x0 >= x1 || y0 >= y1) return;
    for (int py = y0; py < y1; py++) {
        uint8_t *row = g_fb + (py * CW_W + x0) * 4;
        if (a == 255) {
            for (int px = x0; px < x1; px++, row += 4) {
                row[0] = r; row[1] = g; row[2] = b; row[3] = 255;
            }
        } else {
            uint32_t inv = 255 - a;
            uint32_t ra = r * a, ga = g * a, ba = b * a;
            for (int px = x0; px < x1; px++, row += 4) {
                row[0] = (uint8_t)((ra + row[0] * inv) >> 8);
                row[1] = (uint8_t)((ga + row[1] * inv) >> 8);
                row[2] = (uint8_t)((ba + row[2] * inv) >> 8);
                row[3] = 255;
            }
        }
    }
}

static void c_blit(const CwSurface *src, int dx, int dy, int sx, int sy, int sw, int sh,
                   int opacity, uint32_t tint_rgb) {
    if (!src || !src->pixels || opacity <= 0 || sw <= 0 || sh <= 0) return;
    int tr = (tint_rgb >> 16) & 0xFF;
    int tg = (tint_rgb >> 8) & 0xFF;
    int tb = tint_rgb & 0xFF;
    int tinted = (tint_rgb != 0xFFFFFF);

    for (int y = 0; y < sh; y++) {
        int py = dy + y;
        if (py < 0 || py >= CW_H) continue;
        int src_y = sy + y;
        if (src_y < 0 || src_y >= src->height) continue;
        const uint8_t *srow = src->pixels + (src_y * src->width) * 4;
        uint8_t *drow = g_fb + (py * CW_W) * 4;
        for (int x = 0; x < sw; x++) {
            int px = dx + x;
            if (px < 0 || px >= CW_W) continue;
            int src_x = sx + x;
            if (src_x < 0 || src_x >= src->width) continue;
            const uint8_t *sp = srow + src_x * 4;
            uint8_t sa = (opacity == 255) ? sp[3] : (uint8_t)((sp[3] * opacity) >> 8);
            if (sa == 0) continue;
            uint8_t sr = sp[0], sg = sp[1], sb = sp[2];
            if (tinted) {
                sr = (uint8_t)((sr * tr) >> 8);
                sg = (uint8_t)((sg * tg) >> 8);
                sb = (uint8_t)((sb * tb) >> 8);
            }
            blend_pixel(drow + px * 4, sr, sg, sb, sa);
        }
    }
}

static void c_blit_scaled(const CwSurface *src, int dx, int dy, int dw, int dh,
                          int sx, int sy, int sw, int sh, int opacity, uint32_t tint_rgb) {
    if (!src || !src->pixels || opacity <= 0 || dw <= 0 || dh <= 0 || sw <= 0 || sh <= 0) return;
    if (dw == sw && dh == sh) {
        c_blit(src, dx, dy, sx, sy, sw, sh, opacity, tint_rgb);
        return;
    }
    int tr = (tint_rgb >> 16) & 0xFF;
    int tg = (tint_rgb >> 8) & 0xFF;
    int tb = tint_rgb & 0xFF;
    int tinted = (tint_rgb != 0xFFFFFF);

    for (int y = 0; y < dh; y++) {
        int py = dy + y;
        if (py < 0 || py >= CW_H) continue;
        int src_y = sy + (y * sh) / dh;
        if (src_y < 0 || src_y >= src->height) continue;
        const uint8_t *srow = src->pixels + (src_y * src->width) * 4;
        uint8_t *drow = g_fb + (py * CW_W) * 4;
        for (int x = 0; x < dw; x++) {
            int px = dx + x;
            if (px < 0 || px >= CW_W) continue;
            int src_x = sx + (x * sw) / dw;
            if (src_x < 0 || src_x >= src->width) continue;
            const uint8_t *sp = srow + src_x * 4;
            uint8_t sa = (opacity == 255) ? sp[3] : (uint8_t)((sp[3] * opacity) >> 8);
            if (sa == 0) continue;
            uint8_t sr = sp[0], sg = sp[1], sb = sp[2];
            if (tinted) {
                sr = (uint8_t)((sr * tr) >> 8);
                sg = (uint8_t)((sg * tg) >> 8);
                sb = (uint8_t)((sb * tb) >> 8);
            }
            blend_pixel(drow + px * 4, sr, sg, sb, sa);
        }
    }
}

/* ============================================================================
 * RPG Maker MZ Autotile Tables (Floor 48 shapes, Wall 16 shapes, Waterfall 4)
 * Each shape defines 4 quarter-tiles (24x24) as (qx, qy) in a 2x3 mini-tile grid
 * ============================================================================ */
static const uint8_t FLOOR_AUTOTILE_TABLE[48][4][2] = {
    {{2,4},{1,4},{2,3},{1,3}}, {{2,0},{1,4},{2,3},{1,3}}, {{2,4},{3,0},{2,3},{1,3}}, {{2,0},{3,0},{2,3},{1,3}},
    {{2,4},{1,4},{2,3},{3,1}}, {{2,0},{1,4},{2,3},{3,1}}, {{2,4},{3,0},{2,3},{3,1}}, {{2,0},{3,0},{2,3},{3,1}},
    {{2,4},{1,4},{2,1},{1,3}}, {{2,0},{1,4},{2,1},{1,3}}, {{2,4},{3,0},{2,1},{1,3}}, {{2,0},{3,0},{2,1},{1,3}},
    {{2,4},{1,4},{2,1},{3,1}}, {{2,0},{1,4},{2,1},{3,1}}, {{2,4},{3,0},{2,1},{3,1}}, {{2,0},{3,0},{2,1},{3,1}},
    {{0,4},{1,4},{0,3},{1,3}}, {{0,4},{3,0},{0,3},{1,3}}, {{0,4},{1,4},{0,3},{3,1}}, {{0,4},{3,0},{0,3},{3,1}},
    {{2,2},{1,2},{2,3},{1,3}}, {{2,2},{1,2},{2,3},{3,1}}, {{2,2},{1,2},{2,1},{1,3}}, {{2,2},{1,2},{2,1},{3,1}},
    {{2,4},{3,4},{2,3},{3,3}}, {{2,4},{3,4},{2,1},{3,3}}, {{2,0},{3,4},{2,3},{3,3}}, {{2,0},{3,4},{2,1},{3,3}},
    {{2,4},{1,4},{2,5},{1,5}}, {{2,0},{1,4},{2,5},{1,5}}, {{2,4},{3,0},{2,5},{1,5}}, {{2,0},{3,0},{2,5},{1,5}},
    {{0,4},{3,4},{0,3},{3,3}}, {{2,2},{1,2},{2,5},{1,5}}, {{0,2},{1,2},{0,3},{1,3}}, {{0,2},{1,2},{0,3},{3,1}},
    {{2,2},{3,2},{2,3},{3,3}}, {{2,2},{3,2},{2,1},{3,3}}, {{2,4},{3,4},{2,5},{3,5}}, {{2,0},{3,4},{2,5},{3,5}},
    {{0,4},{1,4},{0,5},{1,5}}, {{0,4},{3,0},{0,5},{1,5}}, {{0,2},{3,2},{0,3},{3,3}}, {{0,2},{1,2},{0,5},{1,5}},
    {{0,4},{3,4},{0,5},{3,5}}, {{2,2},{3,2},{2,5},{3,5}}, {{0,2},{3,2},{0,5},{3,5}}, {{0,0},{1,0},{0,1},{1,1}}
};

static const uint8_t WALL_AUTOTILE_TABLE[16][4][2] = {
    {{2,2},{1,2},{2,1},{1,1}}, {{0,2},{1,2},{0,1},{1,1}}, {{2,0},{1,0},{2,1},{1,1}}, {{0,0},{1,0},{0,1},{1,1}},
    {{2,2},{3,2},{2,1},{3,1}}, {{0,2},{3,2},{0,1},{3,1}}, {{2,0},{3,0},{2,1},{3,1}}, {{0,0},{3,0},{0,1},{3,1}},
    {{2,2},{1,2},{2,3},{1,3}}, {{0,2},{1,2},{0,3},{1,3}}, {{2,0},{1,0},{2,3},{1,3}}, {{0,0},{1,0},{0,3},{1,3}},
    {{2,2},{3,2},{2,3},{3,3}}, {{0,2},{3,2},{0,3},{3,3}}, {{2,0},{3,0},{2,3},{3,3}}, {{0,0},{3,0},{0,3},{3,3}}
};

static const uint8_t WATERFALL_AUTOTILE_TABLE[4][4][2] = {
    {{2,0},{1,0},{2,1},{1,1}}, {{0,0},{1,0},{0,1},{1,1}},
    {{2,0},{3,0},{2,1},{3,1}}, {{0,0},{3,0},{0,1},{3,1}}
};

static void draw_single_tile(int tile_id, int dx, int dy, CwSurface **sets, int anim_frame) {
    if (tile_id <= 0) return;
    /* Normal B/C/D/E tiles: 0..1023 */
    if (tile_id < 1024) {
        int set_idx = 5 + (tile_id / 256);
        CwSurface *s = sets[set_idx];
        if (!s) return;
        int sx = (((tile_id / 128) % 2) * 8 + (tile_id % 8)) * 48;
        int sy = (((tile_id % 256) / 8) % 16) * 48;
        c_blit(s, dx, dy, sx, sy, 48, 48, 255, 0xFFFFFF);
        return;
    }
    /* A5 normal tiles: 1536..2047 */
    if (tile_id >= 1536 && tile_id < 2048) {
        CwSurface *s = sets[4];
        if (!s) return;
        int id = tile_id - 1536;
        int sx = (id % 8) * 48;
        int sy = (id / 8) * 48;
        c_blit(s, dx, dy, sx, sy, 48, 48, 255, 0xFFFFFF);
        return;
    }
    /* Autotiles A1..A4: 2048..8191 */
    if (tile_id >= 2048) {
        int kind = (tile_id - 2048) / 48;
        int shape = (tile_id - 2048) % 48;
        int tx = kind % 8;
        int ty = kind / 8;
        int set_idx = 0;
        int bx = 0, by = 0;
        const uint8_t (*table)[4][2] = FLOOR_AUTOTILE_TABLE;
        int anim_x = 0, anim_y = 0;
        static const int anim_seq[4] = {0, 1, 2, 1};
        int af = anim_seq[anim_frame & 3];

        if (tile_id < 2816) { /* A1 */
            set_idx = 0;
            if (kind == 0) { bx = 0; by = 0; anim_x = af * 2; }
            else if (kind == 1) { bx = 0; by = 3; anim_x = af * 2; }
            else if (kind == 2) { bx = 6; by = 0; }
            else if (kind == 3) { bx = 6; by = 3; }
            else {
                bx = (tx / 4) * 8;
                by = (ty * 6) + ((tx / 2) % 2) * 3;
                if (kind % 2 == 0) {
                    anim_x = af * 2;
                } else {
                    bx += 6;
                    table = WATERFALL_AUTOTILE_TABLE;
                    shape &= 3;
                    anim_y = anim_frame % 3;
                }
            }
        } else if (tile_id < 4352) { /* A2 */
            set_idx = 1;
            bx = tx * 2;
            by = (ty - 2) * 3;
        } else if (tile_id < 5888) { /* A3 */
            set_idx = 2;
            bx = tx * 2;
            by = (ty - 6) * 2;
            table = WALL_AUTOTILE_TABLE;
            shape &= 15;
        } else { /* A4 */
            set_idx = 3;
            bx = tx * 2;
            int ty4 = ty - 10;
            by = (int)(ty4 * 2.5 + (ty4 % 2 == 1 ? 0.5 : 0.0));
            if (ty4 % 2 == 1) {
                table = WALL_AUTOTILE_TABLE;
                shape &= 15;
            }
        }
        CwSurface *s = sets[set_idx];
        if (!s) return;
        for (int q = 0; q < 4; q++) {
            int qsx = (bx * 2 + table[shape][q][0] + anim_x * 2) * 24;
            int qsy = (by * 2 + table[shape][q][1] + anim_y * 2) * 24;
            int qdx = dx + (q % 2) * 24;
            int qdy = dy + (q / 2) * 24;
            c_blit(s, qdx, qdy, qsx, qsy, 24, 24, 255, 0xFFFFFF);
        }
    }
}

/* ============================================================================
 * Audio Engine (Streaming OGG BGM/ME + Polyphonic OGG/WAV SE)
 * ============================================================================ */
typedef struct {
    int active;
    int loop;
    float vol;
    stb_vorbis *vorbis;
    int vorbis_sr;
    double resamp_frac;
    int16_t prev_l, prev_r;
    int16_t *wav_pcm;
    int wav_frames;
    int wav_pos;
} SoundSlot;

#define MAX_SE 8
static SoundSlot g_bgm;
static SoundSlot g_me;
static SoundSlot g_se[MAX_SE];
static pthread_mutex_t g_audio_mtx = PTHREAD_MUTEX_INITIALIZER;
static int g_audio_running = 0;

static void close_slot(SoundSlot *s) {
    if (s->vorbis) { stb_vorbis_close(s->vorbis); s->vorbis = NULL; }
    if (s->wav_pcm) { free(s->wav_pcm); s->wav_pcm = NULL; }
    s->active = 0;
    s->vorbis_sr = AUDIO_SR;
    s->resamp_frac = 0.0;
    s->prev_l = 0; s->prev_r = 0;
    s->wav_frames = 0;
    s->wav_pos = 0;
}

static int load_wav_file(const char *path, int16_t **out_pcm, int *out_frames) {
    FILE *fp = fopen(path, "rb");
    if (!fp) return 0;
    uint8_t hdr[44];
    if (fread(hdr, 1, 44, fp) != 44 || memcmp(hdr, "RIFF", 4) != 0) {
        fclose(fp); return 0;
    }
    uint16_t ch = (uint16_t)(hdr[22] | (hdr[23] << 8));
    uint16_t bps = (uint16_t)(hdr[34] | (hdr[35] << 8));
    if (bps != 16 || (ch != 1 && ch != 2)) { fclose(fp); return 0; }
    /* Find 'data' chunk */
    fseek(fp, 12, SEEK_SET);
    uint8_t chdr[8];
    uint32_t data_sz = 0;
    while (fread(chdr, 1, 8, fp) == 8) {
        uint32_t sz = (uint32_t)chdr[4] | ((uint32_t)chdr[5] << 8) | ((uint32_t)chdr[6] << 16) | ((uint32_t)chdr[7] << 24);
        if (memcmp(chdr, "data", 4) == 0) { data_sz = sz; break; }
        fseek(fp, (long)sz, SEEK_CUR);
    }
    if (data_sz == 0) { fclose(fp); return 0; }
    int frames = (int)(data_sz / (ch * 2));
    int16_t *raw = (int16_t *)malloc(data_sz);
    if (!raw) { fclose(fp); return 0; }
    fread(raw, 1, data_sz, fp);
    fclose(fp);
    if (ch == 2) {
        *out_pcm = raw;
        *out_frames = frames;
    } else {
        int16_t *stereo = (int16_t *)malloc((size_t)frames * 4);
        for (int i = 0; i < frames; i++) {
            stereo[i * 2] = raw[i];
            stereo[i * 2 + 1] = raw[i];
        }
        free(raw);
        *out_pcm = stereo;
        *out_frames = frames;
    }
    return 1;
}

static void mix_slot(SoundSlot *s, float *ml, float *mr, int n) {
    if (!s->active) return;
    if (s->vorbis) {
        if (s->vorbis_sr <= 0 || s->vorbis_sr == AUDIO_SR) {
            int16_t buf[4096];
            int filled = 0;
            while (filled < n) {
                int got = stb_vorbis_get_samples_short_interleaved(s->vorbis, 2, buf, (n - filled) * 2);
                if (got > 0) {
                    for (int i = 0; i < got; i++) {
                        ml[filled + i] += (buf[i * 2] / 32768.0f) * s->vol;
                        mr[filled + i] += (buf[i * 2 + 1] / 32768.0f) * s->vol;
                    }
                    filled += got;
                } else if (s->loop) {
                    stb_vorbis_seek_start(s->vorbis);
                    int r = stb_vorbis_get_samples_short_interleaved(s->vorbis, 2, buf, (n - filled) * 2);
                    if (r <= 0) { close_slot(s); break; }
                    for (int i = 0; i < r; i++) {
                        ml[filled + i] += (buf[i * 2] / 32768.0f) * s->vol;
                        mr[filled + i] += (buf[i * 2 + 1] / 32768.0f) * s->vol;
                    }
                    filled += r;
                } else {
                    close_slot(s);
                    break;
                }
            }
        } else {
            /* Resample non-44.1kHz OGG (e.g. 48kHz) cleanly to 44.1kHz */
            double step = (double)s->vorbis_sr / (double)AUDIO_SR;
            int need_in = (int)ceil(n * step) + 4;
            if (need_in > 3072) need_in = 3072;
            int16_t in_buf[3072 * 2];
            int got_total = 0;
            while (got_total < need_in) {
                int got = stb_vorbis_get_samples_short_interleaved(s->vorbis, 2, in_buf + got_total * 2, (need_in - got_total) * 2);
                if (got > 0) {
                    got_total += got;
                } else if (s->loop) {
                    stb_vorbis_seek_start(s->vorbis);
                    int r = stb_vorbis_get_samples_short_interleaved(s->vorbis, 2, in_buf + got_total * 2, (need_in - got_total) * 2);
                    if (r <= 0) { close_slot(s); break; }
                    got_total += r;
                } else {
                    break;
                }
            }
            if (got_total == 0) { close_slot(s); return; }
            double pos = 0.0;
            for (int i = 0; i < n; i++) {
                int idx = (int)pos;
                if (idx >= got_total) {
                    if (!s->loop) close_slot(s);
                    break;
                }
                int idx2 = (idx + 1 < got_total) ? idx + 1 : idx;
                float frac = (float)(pos - idx);
                float sl = in_buf[idx * 2] * (1.0f - frac) + in_buf[idx2 * 2] * frac;
                float sr = in_buf[idx * 2 + 1] * (1.0f - frac) + in_buf[idx2 * 2 + 1] * frac;
                ml[i] += (sl / 32768.0f) * s->vol;
                mr[i] += (sr / 32768.0f) * s->vol;
                pos += step;
            }
        }
    } else if (s->wav_pcm) {
        for (int i = 0; i < n; i++) {
            if (s->wav_pos >= s->wav_frames) {
                if (s->loop) s->wav_pos = 0;
                else { close_slot(s); break; }
            }
            ml[i] += (s->wav_pcm[s->wav_pos * 2] / 32768.0f) * s->vol;
            mr[i] += (s->wav_pcm[s->wav_pos * 2 + 1] / 32768.0f) * s->vol;
            s->wav_pos++;
        }
    }
}

static void mix_audio_s16(int16_t *out, int frames) {
    int n = frames > 2048 ? 2048 : frames;
    float ml[2048], mr[2048];
    memset(ml, 0, (size_t)n * sizeof(float));
    memset(mr, 0, (size_t)n * sizeof(float));

    pthread_mutex_lock(&g_audio_mtx);
    if (g_me.active) mix_slot(&g_me, ml, mr, n);
    else mix_slot(&g_bgm, ml, mr, n);
    for (int i = 0; i < MAX_SE; i++) mix_slot(&g_se[i], ml, mr, n);
    pthread_mutex_unlock(&g_audio_mtx);

    for (int i = 0; i < n; i++) {
        float l = ml[i], r = mr[i];
        if (l > 1.0f) l = 1.0f; else if (l < -1.0f) l = -1.0f;
        if (r > 1.0f) r = 1.0f; else if (r < -1.0f) r = -1.0f;
        out[i * 2] = (int16_t)(l * 32767.0f);
        out[i * 2 + 1] = (int16_t)(r * 32767.0f);
    }
}

/* ============================================================================
 * Platform Backend: Desktop SDL2 vs Miyoo Mini (/dev/fb0 + evdev + FIFO)
 * ============================================================================ */
#ifdef MIYOO_DEVICE
static int g_fb_fd = -1;
static uint8_t *g_fb_mem = NULL;
static size_t g_fb_len = 0;
static struct fb_fix_screeninfo g_finfo;
static struct fb_var_screeninfo g_vinfo;
static int g_ev_fd = -1;
static pthread_t g_audio_thread;
static uint16_t g_scale_x[640];
static uint16_t g_scale_y[480];

static void *miyoo_audio_thread(void *arg) {
    (void)arg;
    int fd = open("/dev/dsp", O_WRONLY);
    if (fd >= 0) {
        int fmt = AFMT_S16_LE;
        int ch = 2;
        int sr = AUDIO_SR;
        ioctl(fd, SNDCTL_DSP_SETFMT, &fmt);
        ioctl(fd, SNDCTL_DSP_CHANNELS, &ch);
        ioctl(fd, SNDCTL_DSP_SPEED, &sr);
        fprintf(stderr, "[cw_audio] opened /dev/dsp fmt=%d ch=%d sr=%d\n", fmt, ch, sr);
    } else {
        fprintf(stderr, "[cw_audio] /dev/dsp failed (%s), trying fifo\n", strerror(errno));
        fd = open("/tmp/onion_audioserver_fifo", O_WRONLY | O_NONBLOCK);
    }
    int16_t buf[1024 * 2];
    struct timespec ts = {0, 23219954};
    while (g_audio_running) {
        mix_audio_s16(buf, 1024);
        if (fd >= 0) {
            ssize_t w = write(fd, buf, sizeof(buf));
            if (w < 0 && (errno == EAGAIN || errno == EPIPE)) nanosleep(&ts, NULL);
        } else {
            nanosleep(&ts, NULL);
        }
    }
    if (fd >= 0) close(fd);
    return NULL;
}

static int platform_init(const char *title) {
    (void)title;
    for (int x = 0; x < 640; x++) g_scale_x[x] = (uint16_t)((x * CW_W) / 640);
    for (int y = 0; y < 480; y++) g_scale_y[y] = (uint16_t)((y * CW_H) / 480);
    g_fb_fd = open("/dev/fb0", O_RDWR);
    if (g_fb_fd >= 0) {
        ioctl(g_fb_fd, FBIOGET_FSCREENINFO, &g_finfo);
        ioctl(g_fb_fd, FBIOGET_VSCREENINFO, &g_vinfo);
        g_fb_len = g_finfo.smem_len;
        g_fb_mem = (uint8_t *)mmap(NULL, g_fb_len, PROT_READ | PROT_WRITE, MAP_SHARED, g_fb_fd, 0);
        if (g_fb_mem == MAP_FAILED) g_fb_mem = NULL;
    }
    g_ev_fd = open("/dev/input/event0", O_RDONLY | O_NONBLOCK);
    g_audio_running = 1;
    pthread_create(&g_audio_thread, NULL, miyoo_audio_thread, NULL);
    return 0;
}

static void platform_poll(void) {
    if (g_ev_fd < 0) return;
    struct input_event ev;
    while (read(g_ev_fd, &ev, sizeof(ev)) == sizeof(ev)) {
        if (ev.type != EV_KEY) continue;
        uint8_t p = (ev.value != 0) ? 1 : 0;
        switch (ev.code) {
            case 103: g_btn_curr[0] = p; break; /* Up */
            case 108: g_btn_curr[1] = p; break; /* Down */
            case 105: g_btn_curr[2] = p; break; /* Left */
            case 106: g_btn_curr[3] = p; break; /* Right */
            case 57:  g_btn_curr[4] = p; break; /* A -> OK */
            case 29:  g_btn_curr[5] = p; break; /* B -> Cancel */
            case 42:  g_btn_curr[6] = p; break; /* X -> Menu */
            case 56:  g_btn_curr[7] = p; break; /* Y -> Dash/Shift */
            case 18:  g_btn_curr[8] = p; break; /* L1 -> PageUp */
            case 20:  g_btn_curr[9] = p; break; /* R1 -> PageDown */
            case 28:  g_btn_curr[6] = p; break; /* Start -> Menu */
            case 97:  g_miyoo_select = p; break;
            case 1:   g_miyoo_menu = p; break;
            default: break;
        }
        if (g_miyoo_menu && g_miyoo_select) g_quit = 1;
    }
}

static void platform_present(void) {
    if (!g_fb_mem) return;
    ioctl(g_fb_fd, FBIOGET_VSCREENINFO, &g_vinfo);
    uint32_t *fb = (uint32_t *)(g_fb_mem + (size_t)g_vinfo.yoffset * g_finfo.line_length);
    int stride32 = (int)(g_finfo.line_length / 4);
    uint32_t row_buf[640];
    for (int dy = 0; dy < 480; dy++) {
        const uint8_t *srow = g_fb + (size_t)g_scale_y[dy] * CW_W * 4;
        int darken = g_crt_enabled && (dy & 1);
        for (int dx = 0; dx < 640; dx++) {
            const uint8_t *sp = srow + (size_t)g_scale_x[dx] * 4;
            uint32_t r = sp[0], g = sp[1], b = sp[2];
            if (darken) {
                r = (r * 200) >> 8;
                g = (g * 200) >> 8;
                b = (b * 200) >> 8;
            }
            row_buf[639 - dx] = 0xFF000000U | (r << 16) | (g << 8) | b;
        }
        memcpy(fb + (479 - dy) * stride32, row_buf, 640 * 4);
    }
}

static void platform_shutdown(void) {
    g_audio_running = 0;
    pthread_join(g_audio_thread, NULL);
    if (g_ev_fd >= 0) { close(g_ev_fd); g_ev_fd = -1; }
    if (g_fb_mem) { munmap(g_fb_mem, g_fb_len); g_fb_mem = NULL; }
    if (g_fb_fd >= 0) { close(g_fb_fd); g_fb_fd = -1; }
}
#else
static SDL_Window *g_win = NULL;
static SDL_Renderer *g_ren = NULL;
static SDL_Texture *g_tex = NULL;
static SDL_AudioDeviceID g_audio_dev = 0;
static int g_headless = 0;
static int g_headless_max = 0;
static char g_ss_path[512] = {0};

static void sdl_audio_cb(void *u, Uint8 *stream, int len) {
    (void)u;
    mix_audio_s16((int16_t *)stream, len / 4);
}

static int platform_init(const char *title) {
    const char *hf = getenv("CW_HEADLESS_FRAMES");
    if (hf && atoi(hf) > 0) { g_headless = 1; g_headless_max = atoi(hf); }
    const char *sp = getenv("CW_SCREENSHOT");
    if (sp && sp[0]) strncpy(g_ss_path, sp, sizeof(g_ss_path) - 1);
    if (g_headless) return 0;

    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO) != 0) return -1;
    g_win = SDL_CreateWindow(title ? title : "Chaos Warrior",
                             SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                             CW_W, CW_H, SDL_WINDOW_RESIZABLE);
    g_ren = SDL_CreateRenderer(g_win, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    SDL_RenderSetLogicalSize(g_ren, CW_W, CW_H);
    g_tex = SDL_CreateTexture(g_ren, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_STREAMING, CW_W, CW_H);

    SDL_AudioSpec want, have;
    memset(&want, 0, sizeof(want));
    want.freq = AUDIO_SR;
    want.format = AUDIO_S16SYS;
    want.channels = 2;
    want.samples = 1024;
    want.callback = sdl_audio_cb;
    g_audio_dev = SDL_OpenAudioDevice(NULL, 0, &want, &have, 0);
    if (g_audio_dev) SDL_PauseAudioDevice(g_audio_dev, 0);
    return 0;
}

static void platform_poll(void) {
    if (g_headless) return;
    SDL_Event ev;
    while (SDL_PollEvent(&ev)) {
        if (ev.type == SDL_QUIT) g_quit = 1;
        else if (ev.type == SDL_KEYDOWN || ev.type == SDL_KEYUP) {
            uint8_t p = (ev.type == SDL_KEYDOWN) ? 1 : 0;
            switch (ev.key.keysym.sym) {
                case SDLK_UP: case SDLK_w: g_btn_curr[0] = p; break;
                case SDLK_DOWN: case SDLK_s: g_btn_curr[1] = p; break;
                case SDLK_LEFT: case SDLK_a: g_btn_curr[2] = p; break;
                case SDLK_RIGHT: case SDLK_d: g_btn_curr[3] = p; break;
                case SDLK_z: case SDLK_RETURN: case SDLK_SPACE: g_btn_curr[4] = p; break;
                case SDLK_x: case SDLK_BACKSPACE: g_btn_curr[5] = p; break;
                case SDLK_ESCAPE: g_btn_curr[6] = p; break;
                case SDLK_LSHIFT: case SDLK_RSHIFT: g_btn_curr[7] = p; break;
                case SDLK_q: g_btn_curr[8] = p; break;
                case SDLK_e: g_btn_curr[9] = p; break;
                default: break;
            }
        }
    }
}

static void platform_present(void) {
    if (g_headless) return;
    SDL_UpdateTexture(g_tex, NULL, g_fb, CW_W * 4);
    SDL_RenderClear(g_ren);
    SDL_RenderCopy(g_ren, g_tex, NULL, NULL);
    SDL_RenderPresent(g_ren);
}

static void platform_shutdown(void) {
    if (g_ss_path[0]) stbi_write_png(g_ss_path, CW_W, CW_H, 4, g_fb, CW_W * 4);
    if (g_headless) return;
    if (g_audio_dev) SDL_CloseAudioDevice(g_audio_dev);
    if (g_tex) SDL_DestroyTexture(g_tex);
    if (g_ren) SDL_DestroyRenderer(g_ren);
    if (g_win) SDL_DestroyWindow(g_win);
    SDL_Quit();
}
#endif

/* ============================================================================
 * Python API
 * ============================================================================ */
static PyObject *py_init(PyObject *self, PyObject *args) {
    const char *title = "Chaos Warrior";
    if (!PyArg_ParseTuple(args, "|s", &title)) return NULL;
    memset(g_fb, 0, sizeof(g_fb));
    if (platform_init(title) != 0) {
        PyErr_SetString(PyExc_RuntimeError, "Platform init failed");
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *py_clear(PyObject *self, PyObject *args) {
    int r = 0, g = 0, b = 0;
    if (!PyArg_ParseTuple(args, "|iii", &r, &g, &b)) return NULL;
    c_fill_rect(0, 0, CW_W, CW_H, (uint8_t)r, (uint8_t)g, (uint8_t)b, 255);
    Py_RETURN_NONE;
}

static PyObject *py_fill_rect(PyObject *self, PyObject *args) {
    int x, y, w, h, r, g, b, a = 255;
    if (!PyArg_ParseTuple(args, "iiiiiii|i", &x, &y, &w, &h, &r, &g, &b, &a)) return NULL;
    c_fill_rect(x, y, w, h, (uint8_t)r, (uint8_t)g, (uint8_t)b, (uint8_t)a);
    Py_RETURN_NONE;
}

static PyObject *py_blit(PyObject *self, PyObject *args) {
    PyObject *surf_obj;
    int dx, dy, sx, sy, sw, sh, opacity = 255;
    unsigned long tint = 0xFFFFFF;
    if (!PyArg_ParseTuple(args, "Oiiiiii|ik", &surf_obj, &dx, &dy, &sx, &sy, &sw, &sh, &opacity, &tint))
        return NULL;
    if (surf_obj == Py_None) Py_RETURN_NONE;
    c_blit((CwSurface *)surf_obj, dx, dy, sx, sy, sw, sh, opacity, (uint32_t)tint);
    Py_RETURN_NONE;
}

static PyObject *py_blit_scaled(PyObject *self, PyObject *args) {
    PyObject *surf_obj;
    int dx, dy, dw, dh, sx, sy, sw, sh, opacity = 255;
    unsigned long tint = 0xFFFFFF;
    if (!PyArg_ParseTuple(args, "Oiiiiiiii|ik", &surf_obj, &dx, &dy, &dw, &dh, &sx, &sy, &sw, &sh, &opacity, &tint))
        return NULL;
    if (surf_obj == Py_None) Py_RETURN_NONE;
    c_blit_scaled((CwSurface *)surf_obj, dx, dy, dw, dh, sx, sy, sw, sh, opacity, (uint32_t)tint);
    Py_RETURN_NONE;
}

static PyObject *py_draw_tilemap_layer(PyObject *self, PyObject *args) {
    PyObject *data_seq, *sets_seq, *flags_seq = Py_None;
    int map_w, map_h, cam_x, cam_y, layer, anim_frame, upper_pass = -1;
    if (!PyArg_ParseTuple(args, "OiiiiiOi|Oi", &data_seq, &map_w, &map_h, &cam_x, &cam_y, &layer, &sets_seq, &anim_frame, &flags_seq, &upper_pass))
        return NULL;
    CwSurface *sets[9] = {0};
    Py_ssize_t ns = PySequence_Size(sets_seq);
    for (Py_ssize_t i = 0; i < ns && i < 9; i++) {
        PyObject *item = PySequence_GetItem(sets_seq, i);
        if (item != Py_None && PyObject_TypeCheck(item, &CwSurfaceType))
            sets[i] = (CwSurface *)item;
        Py_DECREF(item);
    }
    Py_ssize_t nflags = (flags_seq != Py_None && PyList_Check(flags_seq)) ? PyList_GET_SIZE(flags_seq) : 0;
    int tx0 = cam_x / 48 - 1;
    int ty0 = cam_y / 48 - 1;
    int tx1 = (cam_x + CW_W) / 48 + 1;
    int ty1 = (cam_y + CW_H) / 48 + 1;
    if (tx0 < 0) tx0 = 0;
    if (ty0 < 0) ty0 = 0;
    if (tx1 >= map_w) tx1 = map_w - 1;
    if (ty1 >= map_h) ty1 = map_h - 1;

    Py_ssize_t layer_off = (Py_ssize_t)layer * map_w * map_h;
    for (int ty = ty0; ty <= ty1; ty++) {
        int dy = ty * 48 - cam_y;
        Py_ssize_t row_off = layer_off + (Py_ssize_t)ty * map_w;
        for (int tx = tx0; tx <= tx1; tx++) {
            PyObject *v = PyList_GET_ITEM(data_seq, row_off + tx);
            int tid = (int)PyLong_AsLong(v);
            if (tid > 0) {
                if (upper_pass >= 0 && tid < nflags) {
                    int fl = (int)PyLong_AsLong(PyList_GET_ITEM(flags_seq, tid));
                    int is_star = (fl & 0x10) != 0;
                    if (is_star != upper_pass) continue;
                }
                draw_single_tile(tid, tx * 48 - cam_x, dy, sets, anim_frame);
            }
        }
    }
    Py_RETURN_NONE;
}

static PyObject *py_draw_tile(PyObject *self, PyObject *args) {
    int tile_id, dx, dy, anim_frame;
    PyObject *sets_seq;
    if (!PyArg_ParseTuple(args, "iiiOi", &tile_id, &dx, &dy, &sets_seq, &anim_frame))
        return NULL;
    CwSurface *sets[9] = {0};
    Py_ssize_t ns = PySequence_Size(sets_seq);
    for (Py_ssize_t i = 0; i < ns && i < 9; i++) {
        PyObject *item = PySequence_GetItem(sets_seq, i);
        if (item != Py_None && PyObject_TypeCheck(item, &CwSurfaceType))
            sets[i] = (CwSurface *)item;
        Py_DECREF(item);
    }
    draw_single_tile(tile_id, dx, dy, sets, anim_frame);
    Py_RETURN_NONE;
}

static PyObject *py_draw_window(PyObject *self, PyObject *args) {
    PyObject *win_obj;
    int x, y, w, h, opacity = 220;
    if (!PyArg_ParseTuple(args, "Oiiii|i", &win_obj, &x, &y, &w, &h, &opacity)) return NULL;
    /* Classic solid dark-blue RPG window with crisp 2px white border */
    c_fill_rect(x + 2, y + 2, w - 4, h - 4, 16, 20, 64, (uint8_t)opacity);
    if (win_obj != Py_None && PyObject_TypeCheck(win_obj, &CwSurfaceType)) {
        CwSurface *ws = (CwSurface *)win_obj;
        int m = 12;
        /* Corners from RPG Maker MZ window.png (frame at x=96..192, y=0..96) */
        c_blit(ws, x, y, 96, 0, m, m, 255, 0xFFFFFF);
        c_blit(ws, x + w - m, y, 192 - m, 0, m, m, 255, 0xFFFFFF);
        c_blit(ws, x, y + h - m, 96, 96 - m, m, m, 255, 0xFFFFFF);
        c_blit(ws, x + w - m, y + h - m, 192 - m, 96 - m, m, m, 255, 0xFFFFFF);
        /* Edges */
        c_blit_scaled(ws, x + m, y, w - m * 2, m, 96 + m, 0, 96 - m * 2, m, 255, 0xFFFFFF);
        c_blit_scaled(ws, x + m, y + h - m, w - m * 2, m, 96 + m, 96 - m, 96 - m * 2, m, 255, 0xFFFFFF);
        c_blit_scaled(ws, x, y + m, m, h - m * 2, 96, m, m, 96 - m * 2, 255, 0xFFFFFF);
        c_blit_scaled(ws, x + w - m, y + m, m, h - m * 2, 192 - m, m, m, 96 - m * 2, 255, 0xFFFFFF);
    } else {
        c_fill_rect(x, y, w, 2, 240, 240, 240, 255);
        c_fill_rect(x, y + h - 2, w, 2, 240, 240, 240, 255);
        c_fill_rect(x, y, 2, h, 240, 240, 240, 255);
        c_fill_rect(x + w - 2, y, 2, h, 240, 240, 240, 255);
    }
    Py_RETURN_NONE;
}

static PyObject *py_play_bgm(PyObject *self, PyObject *args) {
    const char *path;
    double vol = 0.7;
    int loop = 1;
    if (!PyArg_ParseTuple(args, "s|dp", &path, &vol, &loop)) return NULL;
    pthread_mutex_lock(&g_audio_mtx);
    close_slot(&g_bgm);
    int err = 0;
    g_bgm.vorbis = stb_vorbis_open_filename(path, &err, NULL);
    if (g_bgm.vorbis) {
        stb_vorbis_info info = stb_vorbis_get_info(g_bgm.vorbis);
        g_bgm.vorbis_sr = info.sample_rate;
        g_bgm.active = 1;
        g_bgm.loop = loop;
        g_bgm.vol = (float)vol;
    }
    pthread_mutex_unlock(&g_audio_mtx);
    Py_RETURN_NONE;
}

static PyObject *py_stop_bgm(PyObject *self, PyObject *Py_UNUSED(i)) {
    pthread_mutex_lock(&g_audio_mtx);
    close_slot(&g_bgm);
    pthread_mutex_unlock(&g_audio_mtx);
    Py_RETURN_NONE;
}

static PyObject *py_play_me(PyObject *self, PyObject *args) {
    const char *path;
    double vol = 0.8;
    if (!PyArg_ParseTuple(args, "s|d", &path, &vol)) return NULL;
    pthread_mutex_lock(&g_audio_mtx);
    close_slot(&g_me);
    int err = 0;
    g_me.vorbis = stb_vorbis_open_filename(path, &err, NULL);
    if (g_me.vorbis) {
        stb_vorbis_info info = stb_vorbis_get_info(g_me.vorbis);
        g_me.vorbis_sr = info.sample_rate;
        g_me.active = 1;
        g_me.loop = 0;
        g_me.vol = (float)vol;
    }
    pthread_mutex_unlock(&g_audio_mtx);
    Py_RETURN_NONE;
}

static PyObject *py_play_se(PyObject *self, PyObject *args) {
    const char *path;
    double vol = 0.8;
    if (!PyArg_ParseTuple(args, "s|d", &path, &vol)) return NULL;
    pthread_mutex_lock(&g_audio_mtx);
    int slot = 0;
    for (int i = 0; i < MAX_SE; i++) {
        if (!g_se[i].active) { slot = i; break; }
    }
    close_slot(&g_se[slot]);
    size_t len = strlen(path);
    if (len > 4 && strcmp(path + len - 4, ".wav") == 0) {
        if (load_wav_file(path, &g_se[slot].wav_pcm, &g_se[slot].wav_frames)) {
            g_se[slot].active = 1;
            g_se[slot].loop = 0;
            g_se[slot].vol = (float)vol;
        }
    } else {
        int err = 0;
        g_se[slot].vorbis = stb_vorbis_open_filename(path, &err, NULL);
        if (g_se[slot].vorbis) {
            stb_vorbis_info info = stb_vorbis_get_info(g_se[slot].vorbis);
            g_se[slot].vorbis_sr = info.sample_rate;
            g_se[slot].active = 1;
            g_se[slot].loop = 0;
            g_se[slot].vol = (float)vol;
        }
    }
    pthread_mutex_unlock(&g_audio_mtx);
    Py_RETURN_NONE;
}

static PyObject *py_btn(PyObject *self, PyObject *args) {
    int idx;
    if (!PyArg_ParseTuple(args, "i", &idx)) return NULL;
    if (idx >= 0 && idx < BTN_COUNT && g_btn_hold[idx] > 0) Py_RETURN_TRUE;
    Py_RETURN_FALSE;
}

static PyObject *py_btnp(PyObject *self, PyObject *args) {
    int idx, hold = 15, rep = 4;
    if (!PyArg_ParseTuple(args, "i|ii", &idx, &hold, &rep)) return NULL;
    if (idx < 0 || idx >= BTN_COUNT) Py_RETURN_FALSE;
    int h = g_btn_hold[idx];
    if (h == 1) Py_RETURN_TRUE;
    if (hold > 0 && h >= hold + 1 && ((h - hold - 1) % (rep > 0 ? rep : 1)) == 0) Py_RETURN_TRUE;
    Py_RETURN_FALSE;
}

static PyObject *py_set_btn(PyObject *self, PyObject *args) {
    int idx, val;
    if (!PyArg_ParseTuple(args, "ii", &idx, &val)) return NULL;
    if (idx >= 0 && idx < BTN_COUNT) g_btn_curr[idx] = val ? 1 : 0;
    Py_RETURN_NONE;
}

static PyObject *py_step(PyObject *self, PyObject *Py_UNUSED(i)) {
    platform_poll();
    for (int i = 0; i < BTN_COUNT; i++) {
        if (g_btn_curr[i]) g_btn_hold[i]++;
        else g_btn_hold[i] = 0;
    }
    return PyLong_FromLong(g_quit ? 0 : 1);
}

static double now_sec(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;
}

static double g_next_t = 0.0;

static PyObject *py_present(PyObject *self, PyObject *Py_UNUSED(i)) {
    platform_present();
    g_frame_count++;
#ifndef MIYOO_DEVICE
    if (g_headless) {
        if (g_frame_count >= g_headless_max) g_quit = 1;
        return PyLong_FromLong(g_frame_count);
    }
#endif
    double dt = 1.0 / 60.0;
    double t = now_sec();
    if (g_next_t == 0.0) g_next_t = t;
    g_next_t += dt;
    double rem = g_next_t - t;
    if (rem > 0.001) {
        struct timespec ts;
        ts.tv_sec = (time_t)rem;
        ts.tv_nsec = (long)((rem - (double)ts.tv_sec) * 1e9);
        nanosleep(&ts, NULL);
    } else if (rem < -0.1) {
        g_next_t = t;
    }
    return PyLong_FromLong(g_frame_count);
}

static PyObject *py_set_crt(PyObject *self, PyObject *args) {
    int en = 0;
    if (!PyArg_ParseTuple(args, "p", &en)) return NULL;
    g_crt_enabled = en ? 1 : 0;
    Py_RETURN_NONE;
}

static PyObject *py_quit(PyObject *self, PyObject *Py_UNUSED(i)) { g_quit = 1; Py_RETURN_NONE; }
static PyObject *py_shutdown(PyObject *self, PyObject *Py_UNUSED(i)) { platform_shutdown(); Py_RETURN_NONE; }

static PyMethodDef cw_methods[] = {
    {"init", py_init, METH_VARARGS, NULL},
    {"load_png", py_load_png, METH_VARARGS, NULL},
    {"clear", py_clear, METH_VARARGS, NULL},
    {"fill_rect", py_fill_rect, METH_VARARGS, NULL},
    {"blit", py_blit, METH_VARARGS, NULL},
    {"blit_scaled", py_blit_scaled, METH_VARARGS, NULL},
    {"draw_tilemap_layer", py_draw_tilemap_layer, METH_VARARGS, NULL},
    {"draw_tile", py_draw_tile, METH_VARARGS, NULL},
    {"draw_window", py_draw_window, METH_VARARGS, NULL},
    {"play_bgm", py_play_bgm, METH_VARARGS, NULL},
    {"stop_bgm", py_stop_bgm, METH_NOARGS, NULL},
    {"play_me", py_play_me, METH_VARARGS, NULL},
    {"play_se", py_play_se, METH_VARARGS, NULL},
    {"btn", py_btn, METH_VARARGS, NULL},
    {"btnp", py_btnp, METH_VARARGS, NULL},
    {"set_btn", py_set_btn, METH_VARARGS, NULL},
    {"step", py_step, METH_NOARGS, NULL},
    {"present", py_present, METH_NOARGS, NULL},
    {"set_crt", py_set_crt, METH_VARARGS, NULL},
    {"quit", py_quit, METH_NOARGS, NULL},
    {"shutdown", py_shutdown, METH_NOARGS, NULL},
    {NULL}
};

static struct PyModuleDef cw_mod = {
    PyModuleDef_HEAD_INIT, "_cw_native", "Chaos Warrior native C renderer/audio", -1, cw_methods
};

PyMODINIT_FUNC PyInit__cw_native(void) {
    if (PyType_Ready(&CwSurfaceType) < 0) return NULL;
    PyObject *m = PyModule_Create(&cw_mod);
    if (!m) return NULL;
    Py_INCREF(&CwSurfaceType);
    PyModule_AddObject(m, "Surface", (PyObject *)&CwSurfaceType);
    return m;
}
