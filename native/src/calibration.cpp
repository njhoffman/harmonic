#include "harmonic.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace harmonic {
namespace {
constexpr const char* calibration_kind = "harmonic.calibration.v1";

std::string utc_now() {
    const std::time_t now = std::time(nullptr);
    std::tm utc{};
    gmtime_r(&now, &utc);
    char text[32];
    std::strftime(text, sizeof text, "%Y-%m-%dT%H:%M:%SZ", &utc);
    return text;
}

// Parses the file, or explains why it cannot be used. A missing file is valid
// and empty; any other problem leaves `error` set so callers neither apply nor
// overwrite it.
struct Parsed {
    Json::Value root;
    std::string error;
};

Parsed parse(const std::filesystem::path& path) {
    Parsed parsed;
    parsed.root["kind"] = calibration_kind;
    parsed.root["devices"] = Json::Value(Json::objectValue);
    std::error_code code;
    if (!std::filesystem::exists(path, code)) return parsed;
    std::ifstream input(path);
    Json::CharReaderBuilder reader;
    Json::Value root;
    std::string errors;
    if (!input || !Json::parseFromStream(reader, input, &root, &errors)) {
        parsed.error = "unreadable JSON";
        return parsed;
    }
    if (!root.isObject() || root["kind"] != calibration_kind || !root["devices"].isObject()) {
        parsed.error = std::string("expected kind ") + calibration_kind + " with a devices object";
        return parsed;
    }
    for (const auto& name : root["devices"].getMemberNames()) {
        const auto& entry = root["devices"][name];
        if (!entry.isObject() || !entry["offset_ms"].isNumeric() ||
            !std::isfinite(entry["offset_ms"].asDouble()) ||
            std::abs(entry["offset_ms"].asDouble()) > max_offset_seconds * 1000) {
            parsed.error = "device \"" + name + "\" needs a finite offset_ms within +/-" +
                std::to_string(static_cast<int>(max_offset_seconds * 1000));
            return parsed;
        }
    }
    parsed.root = root;
    return parsed;
}
} // namespace

std::filesystem::path calibration_path() {
    const char* config = std::getenv("XDG_CONFIG_HOME");
    if (config && *config && std::filesystem::path(config).is_absolute())
        return std::filesystem::path(config) / "harmonic" / "calibration.json";
    const char* home = std::getenv("HOME");
    if (!home || !*home) throw std::runtime_error("Cannot locate the calibration file: HOME is not set");
    return std::filesystem::path(home) / ".config" / "harmonic" / "calibration.json";
}

Calibration load_calibration(const std::filesystem::path& path, const std::string& device) {
    Calibration calibration;
    calibration.path = path;
    const auto parsed = parse(path);
    calibration.error = parsed.error;
    if (!parsed.error.empty()) return calibration;
    const auto& entry = parsed.root["devices"][device];
    if (entry.isObject()) calibration.offset_ms = entry["offset_ms"].asDouble();
    return calibration;
}

void save_calibration(const std::filesystem::path& path, const std::string& device, double offset_ms) {
    if (!std::isfinite(offset_ms) || std::abs(offset_ms) > max_offset_seconds * 1000)
        throw std::runtime_error("Calibration offset is out of range");
    auto parsed = parse(path);
    if (!parsed.error.empty())
        throw std::runtime_error("Refusing to overwrite " + path.string() + " (" + parsed.error + "); fix or remove it");
    Json::Value entry;
    // Store whole tenths of a millisecond; the controls step in 10 ms.
    entry["offset_ms"] = std::round(offset_ms * 10) / 10;
    entry["saved"] = utc_now();
    entry["player_version"] = HARMONIC_VERSION;
    parsed.root["devices"][device] = entry;
    std::filesystem::create_directories(path.parent_path());
    const auto temporary = std::filesystem::path(path.string() + ".tmp");
    {
        std::ofstream output(temporary);
        Json::StreamWriterBuilder writer;
        writer["indentation"] = "  ";
        output << Json::writeString(writer, parsed.root) << '\n';
        if (!output) throw std::runtime_error("Cannot write " + temporary.string());
    }
    std::filesystem::rename(temporary, path);
}

namespace {
std::int64_t event_sample(int index) {
    return std::llround((calibration_first_seconds + index * calibration_period_seconds) * sample_rate);
}
} // namespace

std::vector<float> calibration_audio() {
    const auto frames = static_cast<std::int64_t>(calibration_length_seconds * sample_rate);
    const auto click = static_cast<std::int64_t>(std::llround(calibration_click_seconds * sample_rate));
    std::vector<float> audio(static_cast<std::size_t>(frames) * channels, 0.0f);
    for (int index = 0;; ++index) {
        const auto start = event_sample(index);
        if (start + click > frames) break;
        for (std::int64_t n = 0; n < click; ++n) {
            // An abrupt start marks the onset; the last quarter fades out to avoid a second click.
            const double fade = std::min(1.0, 4.0 * static_cast<double>(click - n) / click);
            const auto value = static_cast<float>(calibration_click_amplitude * fade *
                std::sin(2 * M_PI * calibration_click_hz * static_cast<double>(n) / sample_rate));
            for (int channel = 0; channel < channels; ++channel)
                audio[static_cast<std::size_t>((start + n) * channels + channel)] = value;
        }
    }
    return audio;
}

bool calibration_flash(double seconds) {
    const double sample = seconds * sample_rate;
    const auto flash = calibration_flash_seconds * sample_rate;
    // Event starts are rounded to samples: check the event at or before this one and the next.
    const int index = static_cast<int>(std::floor((seconds - calibration_first_seconds) / calibration_period_seconds));
    for (const int event : {index, index + 1}) {
        if (event < 0) continue;
        const auto start = static_cast<double>(event_sample(event));
        if (sample >= start && sample < start + flash) return true;
    }
    return false;
}
} // namespace harmonic
