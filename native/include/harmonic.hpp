#pragma once

#include <SDL3/SDL.h>
#include <json/json.h>

#include <array>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace harmonic {

inline constexpr int sample_rate = 48000;
inline constexpr int channels = 2;
inline constexpr double max_offset_seconds = 2.0;

std::string sha256(const void* data, std::size_t bytes);
std::string sha256_file(const std::filesystem::path& path);
std::vector<float> decode_audio(const std::filesystem::path& path);

struct FeatureStream {
    std::string name = "mix", target, role = "mix";
    std::int64_t start_sample = 0;
    std::int64_t sample_count = 0;
    int hop = 0;
    int bands = 0;
    float rms_scale = 1;
    float onset_scale = 1;
    float spectrum_top_db = -10;
    std::vector<float> rms, peak, onset, spectrum;
    bool covers(double seconds) const;
    float interpolate(const std::vector<float>& values, double seconds) const;
    std::vector<float> spectrum_at(double seconds) const;
};

// Per-frame prompt presence probabilities (schema 3). Frame i covers the half-open
// interval [start + i*frame_samples, start + (i+1)*frame_samples). No threshold
// is applied in the bundle; reliability records how the prompt was benchmarked.
struct PresenceStream {
    std::string target, prompt, reliability;
    std::int64_t start_sample = 0;
    std::int64_t sample_count = 0;
    int frame_samples = 0;
    std::vector<float> probability;
    bool covers(double seconds) const;
    float at(double seconds) const;
};

struct Bundle : FeatureStream {
    Json::Value manifest;
    std::filesystem::path audio_path;
    std::vector<float> band_edges;
    std::vector<FeatureStream> sources;
    std::vector<PresenceStream> presence;  // Empty: presence unknown (older results), not absent.
    const PresenceStream* presence_for(const std::string& target) const;
    double duration() const { return static_cast<double>(sample_count) / sample_rate; }
};

Bundle load_bundle(const std::filesystem::path& path, const std::filesystem::path& audio_override = {});

// The scene controller: a few smoothed 0..1 controls computed once per recording from its
// bundle, so visuals read stable values instead of raw features. Smoothing reads slightly
// ahead (the song is known in advance). Vocals and drums use the presence-gated SAM
// streams, bass only its raw level; a mix-only bundle falls back to mix features, with
// voice held at 0 (unknown).
enum class Control { energy, pulse, bass, voice, brightness, intensity };
inline constexpr int control_count = 6;
const char* control_name(Control control);

struct Palette {
    std::string name;
    std::array<float, 3> base, glow, accent;
};
const std::vector<Palette>& all_palettes();
const Palette& palette_named(const std::string& name);  // throws for an unknown name

class SceneController {
public:
    explicit SceneController(const Bundle& bundle);
    float value(Control control, double seconds) const;
    bool has_voice() const { return has_voice_; }
    // A palette from the track's overall tonal brightness and loudness; a stand-in for mood.
    std::string suggested_palette() const;
private:
    std::array<std::vector<float>, control_count> controls_;
    double hop_seconds_ = 0.02;
    float mean_centroid_ = 0.5f, mean_level_db_ = -60;
    bool has_voice_ = false;
};

// Line-timed lyrics (harmonic.lyrics.v1), kept outside the bundle and named by the
// recording's source SHA-256 under lyrics_directory(). The file's correction is the
// owner's timing adjustment: positive shows every line later.
inline constexpr double max_lyrics_offset_seconds = 30.0;
struct LyricLine {
    std::int64_t start_sample = 0, end_sample = 0;
    std::string text;
};
struct Lyrics {
    std::filesystem::path path;
    std::string source_sha256;
    std::vector<LyricLine> lines;
    double offset_ms = 0;
    // The line showing at a lyric time (nullptr between lines), and the next one to start.
    const LyricLine* at(double seconds) const;
    const LyricLine* after(double seconds) const;
};
std::filesystem::path lyrics_directory();
Lyrics load_lyrics(const std::filesystem::path& path, const std::string& source_sha256, std::int64_t sample_count);
// Writes only the correction; the imported lines and their provenance are kept.
void save_lyrics_offset(const Lyrics& lyrics, double offset_ms);

// Owns a single SDL audio stream. All source cursors are on the decoded 48 kHz
// timeline. SDL's stream lock serializes the callback and transport operations.
class Transport {
public:
    explicit Transport(const std::vector<float>& audio);
    ~Transport();
    Transport(const Transport&) = delete;
    Transport& operator=(const Transport&) = delete;
    void resume();
    void pause();
    void seek(double seconds);
    bool paused() const { return paused_; }
    double position();
    double duration() const { return static_cast<double>(audio_.size() / channels) / sample_rate; }
    double buffer_seconds() const { return buffer_seconds_; }
    // "<SDL audio driver>/<output device name>": the key for saved calibration.
    std::string device_key() const;
    // Frames written to the SDL stream that the device has not consumed yet.
    std::int64_t queued_frames();
    std::string error();

private:
    static void SDLCALL callback(void* userdata, SDL_AudioStream* stream, int additional, int total);
    double position_locked();
    void reset_locked(double frame);
    const std::vector<float>& audio_;
    SDL_AudioStream* stream_ = nullptr;
    std::size_t cursor_ = 0;
    double anchor_frame_ = 0, held_frame_ = 0, last_frame_ = 0, seek_floor_ = 0;
    Uint64 anchor_ticks_ = 0;
    double buffer_seconds_ = 0;
    bool paused_ = true, flushed_ = false;
    std::string callback_error_;
};

// UTF-8 to code points; an invalid byte becomes U+FFFD.
std::vector<char32_t> utf8_codepoints(const std::string& text);

// Glyphs from installed fonts: fontconfig's sans-serif face, and for a character it lacks
// the sans-serif face that has it. Rasterized by FreeType into one R8 atlas texture; needs
// a current GL context. No shaping: scripts that join or reorder letters draw unjoined.
class TextFont {
public:
    struct Glyph {
        float advance = 0, left = 0, top = 0, width = 0, height = 0;  // pixels; top is above the baseline
        float u0 = 0, v0 = 0, u1 = 0, v1 = 0;                         // atlas coordinates; empty when width is 0
    };
    TextFont();
    ~TextFont();
    TextFont(const TextFont&) = delete;
    TextFont& operator=(const TextFont&) = delete;
    const Glyph& glyph(char32_t codepoint, int pixel_size);
    float ascender(int pixel_size);
    unsigned int texture() const;
    const std::string& primary_file() const;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

class Renderer {
public:
    Renderer(int width, int height, bool hidden);
    ~Renderer();
    Renderer(const Renderer&) = delete;
    Renderer& operator=(const Renderer&) = delete;
    SDL_Window* window() const { return window_; }
    void set_residuals(bool value) { residuals_ = value; }
    // Raw: show ungated SAM streams even where a presence-gated pair exists (schema 4).
    void set_raw_sources(bool value) { raw_ = value; }
    // Shown after the offset readout: where the current offset came from.
    void set_offset_label(std::string value) { offset_label_ = std::move(value); }
    // Lyrics drawn in the footer; nullptr hides them. Offset in seconds; label as for the feature offset.
    // "2 / 5" while a list plays; empty for one recording.
    void set_playlist_label(std::string value) { playlist_label_ = std::move(value); }
    // The font file for Unicode text, or empty when the pixel font stands in.
    std::string font_file() const { return font_ ? font_->primary_file() : ""; }
    void set_lyrics(const Lyrics* lyrics, double offset, std::string label) {
        lyrics_ = lyrics;
        lyrics_offset_ = offset;
        lyrics_label_ = std::move(label);
    }
    enum class View { graphs, combined, preset, controls };
    // The controls and palette behind the graphs (backdrop) and in the controls view; nullptr: none.
    void set_scene(const SceneController* scene, const Palette* palette) {
        scene_ = scene;
        palette_ = palette;
    }
    void draw(const Bundle& bundle, double seconds, bool paused, double offset, bool relative,
              View view = View::graphs);
    void screenshot(const std::filesystem::path& path);
    std::string frame_checksum();
    // Coordinates below are logical window coordinates, unaffected by display DPI.
    static constexpr float timeline_left = 42, timeline_top = 470;

private:
    // u < 0: a solid color; otherwise the color's alpha times the glyph atlas at (u, v).
    struct Vertex { float x, y, r, g, b, a, u = -1, v = -1; };
    void rect(float x, float y, float w, float h, float r, float g, float b, float a = 1);
    void text(float x, float y, const std::string& value, float scale, float r, float g, float b);
    // Unicode text in the installed sans-serif font, its top at y, cut with "..." to fit
    // max_width; the pixel font (uppercase, '?' for other characters) when no font loaded.
    void unicode_text(float x, float y, const std::string& value, float size, float max_width,
                      float r, float g, float b);
    SDL_Window* window_ = nullptr;
    SDL_GLContext context_ = nullptr;
    unsigned int program_ = 0, vao_ = 0, vbo_ = 0;
    int resolution_ = -1, atlas_ = -1;
    std::unique_ptr<TextFont> font_;
    float density_ = 1;
    bool residuals_ = false;
    bool raw_ = false;
    std::string offset_label_;
    const Lyrics* lyrics_ = nullptr;
    double lyrics_offset_ = 0;
    std::string lyrics_label_;
    std::string playlist_label_;
    const SceneController* scene_ = nullptr;
    const Palette* palette_ = nullptr;
    void backdrop(double seconds, int width, int height);
    void controls_panel(double seconds, float left, float span);
    std::vector<Vertex> vertices_;
};

bool projectm_playback_available();

// Owns preset feedback separately from the UI. Its GL resources must be destroyed
// before the Renderer/context. PCM and animation follow the same sample clock.
class PresetRenderer {
public:
    PresetRenderer(const std::vector<float>& audio, const std::filesystem::path& preset,
                   const std::vector<std::string>& textures = {});
    ~PresetRenderer();
    PresetRenderer(const PresetRenderer&) = delete;
    PresetRenderer& operator=(const PresetRenderer&) = delete;
    void reset();
    void draw(double seconds, int width, int height);
    Json::Value diagnostics() const;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// Per-output-device feature offsets saved from the player (S key). The file is
// $XDG_CONFIG_HOME/harmonic/calibration.json (default ~/.config). A file that
// cannot be parsed is reported in `error`, never applied, and never overwritten.
struct Calibration {
    std::filesystem::path path;
    std::optional<double> offset_ms;
    std::string error;
};
std::filesystem::path calibration_path();
Calibration load_calibration(const std::filesystem::path& path, const std::string& device);
void save_calibration(const std::filesystem::path& path, const std::string& device, double offset_ms);

// The loopback pattern of `harmonic-player --calibrate`: a white flash and a click
// that start on the same timeline sample, first at calibration_first_seconds and then
// every calibration_period_seconds. 8/7 s is no whole number of 24/25/30/50/60 Hz
// frames, so camera and display frame steps average out over a few events.
// harmonic calibrate (calibrate.py) reads a recording of it; keep both in step.
inline constexpr double calibration_first_seconds = 0.5;
inline constexpr double calibration_period_seconds = 8.0 / 7.0;
inline constexpr double calibration_flash_seconds = 0.2;
inline constexpr double calibration_click_seconds = 0.004;
inline constexpr double calibration_click_hz = 2000;
inline constexpr double calibration_click_amplitude = 0.5;
inline constexpr double calibration_length_seconds = 60;  // then it starts over
// Interleaved stereo PCM at sample_rate: silence with one click per event.
std::vector<float> calibration_audio();
// Whether the screen is white at this timeline position.
bool calibration_flash(double seconds);

// Records per-frame CPU, swap, and GPU timing plus scripted seeks for a
// --frame-report. GPU time uses GL_TIMESTAMP pairs, which cannot conflict with
// queries projectM issues; results are read a few frames later to avoid stalls.
class FrameTimer {
public:
    FrameTimer();
    ~FrameTimer();
    FrameTimer(const FrameTimer&) = delete;
    FrameTimer& operator=(const FrameTimer&) = delete;
    void begin(Uint64 now, double position, std::int64_t queued_frames);
    void drawn(Uint64 now);
    void swapped(Uint64 now);
    void seek(Uint64 requested, Uint64 returned, double from, double to);
    // Writes the report; context supplies display, audio, and scenario details.
    void write(const std::filesystem::path& path, Json::Value context);
private:
    static constexpr int ring = 8;
    void collect(bool wait);
    struct Pending { std::size_t frame; bool active; };
    unsigned int queries_[ring * 2] = {};
    Pending pending_[ring] = {};
    std::size_t next_query_ = 0;
    std::vector<Uint64> begin_ns_, draw_ns_, swap_ns_;
    std::vector<double> position_, gpu_ns_;
    std::vector<std::int64_t> queued_;
    Json::Value seeks_{Json::arrayValue};
    int settling_ = -1, presenting_ = -1;
    Uint64 origin_ = 0;
};

void compositor_check(Renderer& renderer, PresetRenderer& preset, const Bundle& bundle,
                      double start, const std::filesystem::path& output);

} // namespace harmonic
