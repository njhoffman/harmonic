#include "harmonic.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace harmonic {
namespace {
constexpr double frame_rate = 50;  // control frames per second (the mix feature rate)

// Low and high percentiles of the finite values, for per-track normalization.
std::pair<float, float> spread(std::vector<float> values, float low, float high) {
    values.erase(std::remove_if(values.begin(), values.end(), [](float v) { return !std::isfinite(v); }), values.end());
    if (values.empty()) return {0, 1};
    std::sort(values.begin(), values.end());
    auto at = [&](float q) { return values[static_cast<std::size_t>(q * (values.size() - 1))]; };
    return {at(low), at(high)};
}

void normalize(std::vector<float>& values, float low, float high) {
    const auto [a, b] = spread(values, low, high);
    const float range = std::max(1e-6f, b - a);
    for (auto& v : values) v = std::isfinite(v) ? std::clamp((v - a) / range, 0.0f, 1.0f) : 0.0f;
}

float decibels(float level) { return 20 * std::log10(std::max(1e-6f, level)); }

// Causal attack/release smoothing, then read `lookahead` seconds ahead: the whole song is
// known, so a control can start moving slightly before the sound it follows.
void smooth(std::vector<float>& values, double attack, double release, double lookahead) {
    if (values.empty()) return;
    const float up = attack > 0 ? static_cast<float>(1 - std::exp(-1 / (attack * frame_rate))) : 1.0f;
    const float down = release > 0 ? static_cast<float>(1 - std::exp(-1 / (release * frame_rate))) : 1.0f;
    float state = values[0];
    for (auto& v : values) {
        state += (v - state) * (v > state ? up : down);
        v = state;
    }
    const auto shift = static_cast<std::size_t>(std::lround(lookahead * frame_rate));
    if (shift == 0) return;
    for (std::size_t i = 0; i < values.size(); ++i) values[i] = values[std::min(values.size() - 1, i + shift)];
}

const FeatureStream* source_for(const Bundle& bundle, const std::string& target, bool gated) {
    const FeatureStream* raw = nullptr;
    for (const auto& source : bundle.sources) {
        if (source.target != target) continue;
        if (gated && source.role == "gated_target") return &source;
        if (source.role == "target") raw = &source;
    }
    return raw;
}

const std::vector<Palette> palettes = {
    // name, base (dark), glow (bright), accent: hand-picked, restrained on a dark interface.
    {"ember", {0.20f, 0.07f, 0.04f}, {0.95f, 0.47f, 0.22f}, {1.00f, 0.78f, 0.42f}},
    {"tide", {0.03f, 0.09f, 0.17f}, {0.22f, 0.58f, 0.92f}, {0.55f, 0.88f, 0.96f}},
    {"dusk", {0.11f, 0.05f, 0.17f}, {0.62f, 0.32f, 0.86f}, {0.96f, 0.52f, 0.72f}},
    {"moss", {0.05f, 0.12f, 0.08f}, {0.36f, 0.78f, 0.48f}, {0.84f, 0.92f, 0.52f}},
    {"slate", {0.08f, 0.09f, 0.11f}, {0.55f, 0.62f, 0.70f}, {0.86f, 0.90f, 0.94f}},
};
} // namespace

const std::vector<Palette>& all_palettes() { return palettes; }

const Palette& palette_named(const std::string& name) {
    for (const auto& palette : palettes)
        if (palette.name == name) return palette;
    throw std::runtime_error("Unknown palette " + name + " (ember, tide, dusk, moss, slate)");
}

SceneController::SceneController(const Bundle& bundle) {
    const std::size_t count = bundle.rms.size();
    if (count == 0) throw std::runtime_error("The bundle has no feature frames");
    hop_seconds_ = static_cast<double>(bundle.hop) / sample_rate;
    auto time_of = [&](std::size_t i) { return static_cast<double>(i) * hop_seconds_; };
    auto sampled = [&](const FeatureStream& stream, const std::vector<float>& field) {
        std::vector<float> out(count, 0);
        for (std::size_t i = 0; i < count; ++i)
            if (stream.covers(time_of(i))) out[i] = stream.interpolate(field, time_of(i));
        return out;
    };

    // energy and intensity: the mix level against this track's own range.
    std::vector<float> level(count);
    for (std::size_t i = 0; i < count; ++i) level[i] = decibels(bundle.rms[i]);
    auto& energy = controls_[static_cast<int>(Control::energy)];
    energy = level;
    normalize(energy, 0.10f, 0.95f);
    smooth(energy, 0.30, 1.50, 0.25);
    auto& intensity = controls_[static_cast<int>(Control::intensity)];
    intensity.assign(count, 0);
    {
        // A centered 8 s mean of the level: section-scale build and release.
        const auto half = static_cast<std::ptrdiff_t>(4 * frame_rate);
        double sum = 0;
        std::ptrdiff_t lo = 0, hi = -1;
        for (std::ptrdiff_t i = 0; i < static_cast<std::ptrdiff_t>(count); ++i) {
            const auto want_hi = std::min<std::ptrdiff_t>(count - 1, i + half), want_lo = std::max<std::ptrdiff_t>(0, i - half);
            while (hi < want_hi) sum += level[++hi];
            while (lo < want_lo) sum -= level[lo++];
            intensity[i] = static_cast<float>(sum / (hi - lo + 1));
        }
        normalize(intensity, 0.05f, 0.95f);
    }

    // pulse: drum hits from the gated drum target, else the mix onsets; instant attack, short decay.
    const auto* drums = source_for(bundle, "drums", true);
    auto& pulse = controls_[static_cast<int>(Control::pulse)];
    pulse = drums ? sampled(*drums, drums->onset) : bundle.onset;
    pulse.resize(count, 0);
    normalize(pulse, 0.50f, 0.98f);
    smooth(pulse, 0, 0.15, 0);

    // bass: the bass target as a raw level (never presence), else the mix below 150 Hz.
    const auto* bass_source = source_for(bundle, "bass", false);
    auto& bass = controls_[static_cast<int>(Control::bass)];
    if (bass_source) {
        bass = sampled(*bass_source, bass_source->rms);
    } else {
        bass.assign(count, 0);
        int low_bands = 0;
        while (low_bands + 1 < static_cast<int>(bundle.band_edges.size()) && bundle.band_edges[low_bands + 1] <= 150) ++low_bands;
        for (std::size_t i = 0; i < count; ++i) {
            double power = 0;
            for (int band = 0; band < std::max(1, low_bands); ++band) {
                const float v = bundle.spectrum[i * bundle.bands + band];
                power += static_cast<double>(v) * v;
            }
            bass[i] = static_cast<float>(std::sqrt(power));
        }
    }
    for (auto& v : bass) v = decibels(v);
    normalize(bass, 0.10f, 0.95f);
    smooth(bass, 0.05, 0.30, 0.05);

    // voice: the presence-gated vocal target (closed gate = silence), else unknown and held at 0.
    const auto* vocals = source_for(bundle, "vocals", true);
    auto& voice = controls_[static_cast<int>(Control::voice)];
    voice.assign(count, 0);
    has_voice_ = vocals != nullptr;
    if (vocals) {
        voice = sampled(*vocals, vocals->rms);
        // Silence of the gated stream stays 0; the rest is placed in this track's vocal range.
        std::vector<float> audible;
        for (auto v : voice) if (v > 1e-4f) audible.push_back(decibels(v));
        const auto [a, b] = spread(audible, 0.05f, 0.95f);
        for (auto& v : voice)
            v = v > 1e-4f ? std::clamp(0.25f + 0.75f * (decibels(v) - a) / std::max(1e-6f, b - a), 0.0f, 1.0f) : 0.0f;
        smooth(voice, 0.20, 1.00, 0.20);
    }

    // brightness: where the mix's spectral power sits, as a fraction of the band range.
    auto& brightness = controls_[static_cast<int>(Control::brightness)];
    brightness.assign(count, 0);
    double centroid_sum = 0, level_sum = 0;
    std::size_t audible_frames = 0;
    for (std::size_t i = 0; i < count; ++i) {
        double weighted = 0, total = 0;
        for (int band = 0; band < bundle.bands; ++band) {
            const double v = bundle.spectrum[i * bundle.bands + band];
            weighted += band * v * v;
            total += v * v;
        }
        brightness[i] = total > 1e-12 ? static_cast<float>(weighted / total / std::max(1, bundle.bands - 1)) : NAN;
        if (total > 1e-12 && level[i] > -50) {
            centroid_sum += brightness[i];
            level_sum += level[i];
            ++audible_frames;
        }
    }
    mean_centroid_ = audible_frames ? static_cast<float>(centroid_sum / audible_frames) : 0.5f;
    mean_level_db_ = audible_frames ? static_cast<float>(level_sum / audible_frames) : -60.0f;
    normalize(brightness, 0.05f, 0.95f);
    smooth(brightness, 0.50, 0.50, 0.25);
}

std::string SceneController::suggested_palette() const {
    // A stand-in for mood until a tagger exists: tonal brightness and loudness of the whole track.
    const bool bright = mean_centroid_ > 0.48f, dark = mean_centroid_ < 0.40f;
    const bool loud = mean_level_db_ > -18, quiet = mean_level_db_ < -26;
    if (bright && loud) return "ember";
    if (dark && loud) return "dusk";
    if (dark && quiet) return "tide";
    if (bright && quiet) return "moss";
    return "slate";
}

float SceneController::value(Control control, double seconds) const {
    const auto& values = controls_[static_cast<int>(control)];
    if (values.empty()) return 0;
    const double position = std::clamp(seconds / hop_seconds_, 0.0, static_cast<double>(values.size() - 1));
    const auto i = static_cast<std::size_t>(position);
    const auto j = std::min(values.size() - 1, i + 1);
    return std::lerp(values[i], values[j], static_cast<float>(position - i));
}

const char* control_name(Control control) {
    static constexpr const char* names[] = {"energy", "pulse", "bass", "voice", "brightness", "intensity"};
    return names[static_cast<int>(control)];
}
} // namespace harmonic
