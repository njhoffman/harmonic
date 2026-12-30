#include "harmonic.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <stdexcept>

namespace harmonic {
namespace {
constexpr const char* lyrics_kind = "harmonic.lyrics.v1";

std::string utc_now() {
    const std::time_t now = std::time(nullptr);
    std::tm utc{};
    gmtime_r(&now, &utc);
    char text[32];
    std::strftime(text, sizeof text, "%Y-%m-%dT%H:%M:%SZ", &utc);
    return text;
}

Json::Value read_json(const std::filesystem::path& path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot read " + path.string());
    Json::CharReaderBuilder reader;
    Json::Value root;
    std::string errors;
    if (!Json::parseFromStream(reader, input, &root, &errors)) throw std::runtime_error(path.string() + " is not JSON");
    return root;
}

bool whole(const Json::Value& value) { return value.isIntegral() && !value.isBool(); }

// The checks of lyrics.validate in Python: the same file must be accepted or refused by both.
void validate(const Json::Value& root, const std::string& source_sha256, std::int64_t sample_count) {
    if (!root.isObject() || root["kind"] != lyrics_kind) throw std::runtime_error(std::string("expected kind ") + lyrics_kind);
    const auto& recording = root["recording"];
    if (!recording.isObject() || !recording["source_sha256"].isString())
        throw std::runtime_error("missing recording");
    if (recording["source_sha256"].asString() != source_sha256) throw std::runtime_error("it belongs to another recording");
    if (!whole(recording["sample_count"]) || recording["sample_count"].asInt64() != sample_count ||
        !whole(recording["sample_rate"]) || recording["sample_rate"].asInt() != sample_rate)
        throw std::runtime_error("its sample count or rate differs from the bundle");
    const auto& lines = root["lines"];
    if (!lines.isArray()) throw std::runtime_error("missing lines");
    std::int64_t previous = 0;
    for (const auto& line : lines) {
        if (!line.isObject() || !whole(line["start_sample"]) || !whole(line["end_sample"]) ||
            !line["text"].isString() || line["text"].asString().empty())
            throw std::runtime_error("malformed line");
        const auto start = line["start_sample"].asInt64(), end = line["end_sample"].asInt64();
        if (start < previous || start < 0 || end <= start || end > sample_count)
            throw std::runtime_error("line times out of order or outside the recording");
        previous = start;
    }
    const auto& offset = root["correction"]["offset_ms"];
    if (!root["correction"].isObject() || !offset.isNumeric() || offset.isBool() || !std::isfinite(offset.asDouble()) ||
        std::abs(offset.asDouble()) > max_lyrics_offset_seconds * 1000)
        throw std::runtime_error("correction offset_ms must be a number within +/-30000");
}
} // namespace

std::filesystem::path lyrics_directory() {
    const char* own = std::getenv("HARMONIC_LYRICS_DIR");
    if (own && *own) return own;
    const char* data = std::getenv("XDG_DATA_HOME");
    if (data && *data && std::filesystem::path(data).is_absolute())
        return std::filesystem::path(data) / "harmonic" / "lyrics";
    const char* home = std::getenv("HOME");
    if (!home || !*home) throw std::runtime_error("Cannot locate lyrics: HOME is not set");
    return std::filesystem::path(home) / ".local" / "share" / "harmonic" / "lyrics";
}

Lyrics load_lyrics(const std::filesystem::path& path, const std::string& source_sha256, std::int64_t sample_count) {
    try {
        const auto root = read_json(path);
        validate(root, source_sha256, sample_count);
        Lyrics lyrics;
        lyrics.path = path;
        lyrics.source_sha256 = source_sha256;
        for (const auto& line : root["lines"])
            lyrics.lines.push_back({line["start_sample"].asInt64(), line["end_sample"].asInt64(), line["text"].asString()});
        lyrics.offset_ms = root["correction"]["offset_ms"].asDouble();
        return lyrics;
    } catch (const std::exception& error) {
        throw std::runtime_error("Lyrics " + path.string() + ": " + error.what());
    }
}

void save_lyrics_offset(const Lyrics& lyrics, double offset_ms) {
    if (!std::isfinite(offset_ms) || std::abs(offset_ms) > max_lyrics_offset_seconds * 1000)
        throw std::runtime_error("Lyric offset is out of range");
    // Re-read, so a file changed since loading is checked again and its other fields are kept.
    auto root = read_json(lyrics.path);
    validate(root, lyrics.source_sha256, root["recording"]["sample_count"].asInt64());
    Json::Value correction;
    correction["offset_ms"] = std::round(offset_ms * 10) / 10;
    correction["set"] = utc_now();
    root["correction"] = correction;
    const auto temporary = std::filesystem::path(lyrics.path.string() + ".tmp");
    {
        std::ofstream output(temporary);
        Json::StreamWriterBuilder writer;
        writer["indentation"] = "  ";
        writer["emitUTF8"] = true;
        output << Json::writeString(writer, root) << '\n';
        if (!output) throw std::runtime_error("Cannot write " + temporary.string());
    }
    std::filesystem::rename(temporary, lyrics.path);
}

const LyricLine* Lyrics::at(double seconds) const {
    const auto sample = static_cast<std::int64_t>(std::floor(seconds * sample_rate));
    // The latest line that has started; it shows until its end (the next timestamp).
    auto found = std::upper_bound(lines.begin(), lines.end(), sample,
                                  [](std::int64_t value, const LyricLine& line) { return value < line.start_sample; });
    if (found == lines.begin()) return nullptr;
    --found;
    return sample < found->end_sample ? &*found : nullptr;
}

const LyricLine* Lyrics::after(double seconds) const {
    const auto sample = static_cast<std::int64_t>(std::floor(seconds * sample_rate));
    auto found = std::upper_bound(lines.begin(), lines.end(), sample,
                                  [](std::int64_t value, const LyricLine& line) { return value < line.start_sample; });
    return found == lines.end() ? nullptr : &*found;
}
} // namespace harmonic
