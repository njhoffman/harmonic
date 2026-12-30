#include "harmonic.hpp"

#include <SDL3/SDL_opengl.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <unordered_map>

namespace harmonic {
namespace {
const std::unordered_map<char, std::array<unsigned char, 7>> font = {
    {'A',{14,17,17,31,17,17,17}}, {'B',{30,17,17,30,17,17,30}},
    {'C',{14,17,16,16,16,17,14}}, {'D',{30,17,17,17,17,17,30}},
    {'E',{31,16,16,30,16,16,31}}, {'F',{31,16,16,30,16,16,16}},
    {'G',{14,17,16,23,17,17,15}}, {'H',{17,17,17,31,17,17,17}},
    {'I',{31,4,4,4,4,4,31}}, {'J',{7,2,2,2,18,18,12}},
    {'K',{17,18,20,24,20,18,17}}, {'L',{16,16,16,16,16,16,31}},
    {'M',{17,27,21,21,17,17,17}}, {'N',{17,25,21,19,17,17,17}},
    {'O',{14,17,17,17,17,17,14}}, {'P',{30,17,17,30,16,16,16}},
    {'Q',{14,17,17,17,21,18,13}}, {'R',{30,17,17,30,20,18,17}},
    {'S',{15,16,16,14,1,1,30}}, {'T',{31,4,4,4,4,4,4}},
    {'U',{17,17,17,17,17,17,14}}, {'V',{17,17,17,17,17,10,4}},
    {'W',{17,17,17,21,21,21,10}}, {'X',{17,17,10,4,10,17,17}},
    {'Y',{17,17,10,4,4,4,4}}, {'Z',{31,1,2,4,8,16,31}},
    {'0',{14,17,19,21,25,17,14}}, {'1',{4,12,4,4,4,4,14}},
    {'2',{14,17,1,2,4,8,31}}, {'3',{30,1,1,14,1,1,30}},
    {'4',{2,6,10,18,31,2,2}}, {'5',{31,16,16,30,1,1,30}},
    {'6',{14,16,16,30,17,17,14}}, {'7',{31,1,2,4,8,8,8}},
    {'8',{14,17,17,14,17,17,14}}, {'9',{14,17,17,15,1,1,14}},
    {':',{0,4,4,0,4,4,0}}, {'.',{0,0,0,0,0,12,12}},
    {'-',{0,0,0,31,0,0,0}}, {'/',{1,2,2,4,8,8,16}},
    {'+',{0,4,4,31,4,4,0}}, {'[',{14,8,8,8,8,8,14}},
    {']',{14,2,2,2,2,2,14}}, {'(',{2,4,8,8,8,4,2}},
    {')',{8,4,2,2,2,4,8}}, {'=',{0,31,0,31,0,0,0}},
    {',',{0,0,0,0,0,4,8}}, {'?',{14,17,1,2,4,0,4}},
    {'%',{17,2,4,8,17,0,0}}, {'_',{0,0,0,0,0,0,31}},
};
std::string time_text(double seconds) {
    const int whole = std::max(0, static_cast<int>(seconds));
    std::ostringstream out;
    out << whole / 60 << ':' << std::setfill('0') << std::setw(2) << whole % 60;
    return out.str();
}
std::string number(double value, int precision = 1) {
    std::ostringstream out;
    out << std::fixed << std::setprecision(precision) << value;
    return out.str();
}
GLuint compile(GLenum type, const char* source) {
    const GLuint shader = glCreateShader(type);
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint good = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &good);
    if (!good) {
        std::array<char, 2048> log{};
        glGetShaderInfoLog(shader, log.size(), nullptr, log.data());
        glDeleteShader(shader);
        throw std::runtime_error(std::string("Shader compilation failed: ") + log.data());
    }
    return shader;
}
} // namespace

Renderer::Renderer(int width, int height, bool hidden) {
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
    window_ = SDL_CreateWindow("Harmonic / Source inspector", width, height,
        SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY |
        (hidden ? SDL_WINDOW_HIDDEN : 0));
    if (!window_) throw std::runtime_error(std::string("Create window: ") + SDL_GetError());
    SDL_SetWindowMinimumSize(window_, 920, 720);
    context_ = SDL_GL_CreateContext(window_);
    if (!context_) {
        const std::string error = SDL_GetError();
        SDL_DestroyWindow(window_);
        window_ = nullptr;
        throw std::runtime_error("Create OpenGL 3.3 context: " + error);
    }
    SDL_GL_SetSwapInterval(1);
    const char* vertex = R"GLSL(#version 330 core
layout(location=0) in vec2 position;
layout(location=1) in vec4 color;
layout(location=2) in vec2 texcoord;
uniform vec2 resolution;
out vec4 fragment_color;
out vec2 fragment_texcoord;
void main() {
    gl_Position = vec4(position.x / resolution.x * 2.0 - 1.0,
                       1.0 - position.y / resolution.y * 2.0, 0.0, 1.0);
    fragment_color = color;
    fragment_texcoord = texcoord;
})GLSL";
    const char* fragment = R"GLSL(#version 330 core
in vec4 fragment_color;
in vec2 fragment_texcoord;
uniform sampler2D atlas;
out vec4 output_color;
void main() {
    float coverage = fragment_texcoord.x < 0.0 ? 1.0 : texture(atlas, fragment_texcoord).r;
    output_color = vec4(fragment_color.rgb, fragment_color.a * coverage);
}
)GLSL";
    const auto vs = compile(GL_VERTEX_SHADER, vertex), fs = compile(GL_FRAGMENT_SHADER, fragment);
    program_ = glCreateProgram();
    glAttachShader(program_, vs);
    glAttachShader(program_, fs);
    glLinkProgram(program_);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint good = 0;
    glGetProgramiv(program_, GL_LINK_STATUS, &good);
    if (!good) throw std::runtime_error("Could not link the graph shaders");
    resolution_ = glGetUniformLocation(program_, "resolution");
    atlas_ = glGetUniformLocation(program_, "atlas");
    glGenVertexArrays(1, &vao_);
    glGenBuffers(1, &vbo_);
    glBindVertexArray(vao_);
    glBindBuffer(GL_ARRAY_BUFFER, vbo_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, sizeof(Vertex), nullptr);
    glEnableVertexAttribArray(1);
    glVertexAttribPointer(1, 4, GL_FLOAT, GL_FALSE, sizeof(Vertex), reinterpret_cast<void*>(2 * sizeof(float)));
    glEnableVertexAttribArray(2);
    glVertexAttribPointer(2, 2, GL_FLOAT, GL_FALSE, sizeof(Vertex), reinterpret_cast<void*>(6 * sizeof(float)));
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    // Unicode text is optional: without a usable font, titles and lyrics use the pixel font.
    try {
        font_ = std::make_unique<TextFont>();
    } catch (const std::exception& error) {
        std::cerr << "🟡 Unicode text unavailable (" << error.what() << "); using the pixel font\n";
    }
}

Renderer::~Renderer() {
    if (context_) {
        font_.reset();
        glDeleteBuffers(1, &vbo_);
        glDeleteVertexArrays(1, &vao_);
        glDeleteProgram(program_);
        SDL_GL_DestroyContext(context_);
    }
    if (window_) SDL_DestroyWindow(window_);
}

void Renderer::rect(float x, float y, float w, float h, float r, float g, float b, float a) {
    vertices_.insert(vertices_.end(), {
        {x,y,r,g,b,a}, {x+w,y,r,g,b,a}, {x,y+h,r,g,b,a},
        {x+w,y,r,g,b,a}, {x+w,y+h,r,g,b,a}, {x,y+h,r,g,b,a},
    });
}

// UTF-8 continuation bytes belong to the character before them: each character is one cell,
// and one the ASCII font lacks draws as '?'.
static std::size_t glyph_count(const std::string& value) {
    return static_cast<std::size_t>(std::count_if(value.begin(), value.end(),
        [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; }));
}

static std::string fit_glyphs(const std::string& value, std::size_t limit) {
    if (glyph_count(value) <= limit) return value;
    std::size_t kept = 0, end = 0;
    const std::size_t room = limit > 3 ? limit - 3 : 0;
    for (; end < value.size(); ++end)
        if ((static_cast<unsigned char>(value[end]) & 0xC0) != 0x80 && kept++ == room) break;
    return value.substr(0, end) + "...";
}

void Renderer::text(float x, float y, const std::string& value, float scale, float r, float g, float b) {
    for (unsigned char byte : value) {
        if ((byte & 0xC0) == 0x80) continue;
        const char character = byte < 0x80 ? static_cast<char>(byte) : '?';
        if (character != ' ') {
            const auto found = font.find(static_cast<char>(std::toupper(character)));
            const auto& rows = found == font.end() ? font.at('?') : found->second;
            for (int row = 0; row < 7; ++row)
                for (int col = 0; col < 5; ++col)
                    if (rows[row] & (1 << (4 - col))) rect(x + col * scale, y + row * scale, scale, scale, r, g, b);
        }
        x += scale * 6;
    }
}

void Renderer::unicode_text(float x, float y, const std::string& value, float size, float max_width,
                            float r, float g, float b) {
    if (!font_) {
        // The pixel font is 7 cells high and 6 wide per character.
        const float scale = size / 10;
        text(x, y + size * 0.15f, fit_glyphs(value, static_cast<std::size_t>(std::max(0.0f, max_width / (6 * scale)))),
             scale, r, g, b);
        return;
    }
    // Rasterize at the window's pixel density so text stays sharp on HiDPI displays.
    const int pixels = std::max(4, static_cast<int>(std::lround(size * density_)));
    const float to_logical = 1 / density_;
    const auto codepoints = utf8_codepoints(value);
    auto advance_of = [&](char32_t codepoint) { return font_->glyph(codepoint, pixels).advance * to_logical; };
    std::size_t count = codepoints.size();
    float total = 0;
    for (const auto codepoint : codepoints) total += advance_of(codepoint);
    const bool cut = total > max_width;
    if (cut) {
        const float room = max_width - 3 * advance_of(U'.');
        float used = 0;
        for (count = 0; count < codepoints.size() && used + advance_of(codepoints[count]) <= room; ++count)
            used += advance_of(codepoints[count]);
    }
    const float baseline = y + font_->ascender(pixels) * to_logical;
    auto draw_glyph = [&](char32_t codepoint) {
        const auto& glyph = font_->glyph(codepoint, pixels);
        if (glyph.width > 0) {
            const float left = x + glyph.left * to_logical, top = baseline - glyph.top * to_logical;
            const float right = left + glyph.width * to_logical, bottom = top + glyph.height * to_logical;
            vertices_.insert(vertices_.end(), {
                {left, top, r, g, b, 1, glyph.u0, glyph.v0}, {right, top, r, g, b, 1, glyph.u1, glyph.v0},
                {left, bottom, r, g, b, 1, glyph.u0, glyph.v1}, {right, top, r, g, b, 1, glyph.u1, glyph.v0},
                {right, bottom, r, g, b, 1, glyph.u1, glyph.v1}, {left, bottom, r, g, b, 1, glyph.u0, glyph.v1},
            });
        }
        x += glyph.advance * to_logical;
    };
    for (std::size_t i = 0; i < count; ++i) draw_glyph(codepoints[i]);
    if (cut) for (int i = 0; i < 3; ++i) draw_glyph(U'.');
}

// A restrained vertical wash in the palette: darker with low intensity, a warmer low glow with
// bass, a brief lift on drum hits, and brighter material shifting toward the accent color.
void Renderer::backdrop(double seconds, int width, int height) {
    const auto& p = *palette_;
    const float energy = scene_->value(Control::energy, seconds), pulse = scene_->value(Control::pulse, seconds);
    const float bass = scene_->value(Control::bass, seconds), intensity = scene_->value(Control::intensity, seconds);
    const float brightness = scene_->value(Control::brightness, seconds);
    constexpr int strips = 24;
    const float strip = static_cast<float>(height) / strips;
    for (int i = 0; i < strips; ++i) {
        const float depth = static_cast<float>(i) / (strips - 1);  // 0 at the top, 1 at the bottom
        const float dim = 0.45f + 0.40f * intensity + 0.15f * energy;
        const float glow = depth * depth * (0.05f + 0.16f * bass) + 0.07f * pulse;
        std::array<float, 3> color{};
        for (int c = 0; c < 3; ++c) {
            const float lit = std::lerp(p.glow[c], p.accent[c], brightness * 0.6f);
            color[c] = std::lerp(p.base[c] * dim, lit, std::clamp(glow, 0.0f, 0.35f));
        }
        rect(0, i * strip, static_cast<float>(width), strip + 1, color[0], color[1], color[2]);
    }
}

// One row per control: name, current value, and its curve from 6 s before to 4 s after now.
void Renderer::controls_panel(double seconds, float left, float span) {
    constexpr float top = 150, row = 46;
    rect(left - 14, top - 12, span + 28, row * control_count + 18, 0.031f, 0.047f, 0.067f, 0.72f);
    const auto& p = *palette_;
    const float history_left = left + 300, history_width = span - 300;
    for (int index = 0; index < control_count; ++index) {
        const auto control = static_cast<Control>(index);
        const float y = top + index * row;
        const float value = scene_->value(control, seconds);
        const bool unknown = control == Control::voice && !scene_->has_voice();
        std::string name = control_name(control);
        text(left, y + 6, unknown ? name + " (NO SAM)" : name, 1.4f, 0.65f, 0.77f, 0.83f);
        text(left + 190, y + 6, number(value, 2), 1.4f, 0.51f, 0.65f, 0.73f);
        rect(left, y + 24, 260, 10, 0.09f, 0.15f, 0.2f);
        rect(left, y + 24, 260 * value, 10, p.glow[0], p.glow[1], p.glow[2]);
        rect(history_left, y + 2, history_width, row - 8, 0.046f, 0.072f, 0.1f);
        const int columns = static_cast<int>(history_width);
        const float h = row - 12;
        for (int col = 0; col < columns; col += 2) {
            const double t = seconds - 6.0 + 10.0 * col / std::max(1, columns - 1);
            if (t < 0) continue;
            const float v = scene_->value(control, t);
            const bool future = t > seconds;
            rect(history_left + col, y + 4 + h * (1 - v), 2, 2, future ? p.accent[0] : p.glow[0],
                 future ? p.accent[1] : p.glow[1], future ? p.accent[2] : p.glow[2]);
        }
        rect(history_left + history_width * 0.6f, y + 2, 1, row - 8, 0.87f, 0.96f, 0.94f);
    }
    text(history_left, top + row * control_count - 2, "-6S", 1.1f, 0.43f, 0.56f, 0.65f);
    text(history_left + history_width * 0.6f - 12, top + row * control_count - 2, "NOW", 1.1f, 0.43f, 0.56f, 0.65f);
    text(history_left + history_width - 30, top + row * control_count - 2, "+4S", 1.1f, 0.43f, 0.56f, 0.65f);
    text(left, top + row * control_count - 2, "PALETTE " + p.name, 1.1f, p.accent[0], p.accent[1], p.accent[2]);
}

void Renderer::draw(const Bundle& bundle, double seconds, bool paused, double offset, bool relative, View view) {
    int width, height, pixels_w, pixels_h;
    SDL_GetWindowSize(window_, &width, &height);
    SDL_GetWindowSizeInPixels(window_, &pixels_w, &pixels_h);
    density_ = width > 0 ? std::max(1.0f, static_cast<float>(pixels_w) / width) : 1.0f;
    // projectM owns its GL state. Establish the complete UI state each frame.
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glDrawBuffer(GL_BACK);
    glViewport(0, 0, pixels_w, pixels_h);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glDisable(GL_FRAMEBUFFER_SRGB);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL);
    glEnable(GL_BLEND);
    glBlendEquation(GL_FUNC_ADD);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    const bool own_background = view == View::graphs || view == View::controls;
    if (own_background) {
        glClearColor(0.031f, 0.047f, 0.067f, 1);
        glClear(GL_COLOR_BUFFER_BIT);
    }
    vertices_.clear();
    const float left = timeline_left, span = width - 2 * left;
    if (own_background && scene_ && palette_) backdrop(seconds + offset, width, height);
    if (!own_background) {
        rect(0, 0, width, 132, 0.031f, 0.047f, 0.067f, 0.85f);
        rect(0, 610, width, height - 610, 0.031f, 0.047f, 0.067f, 0.85f);
    }
    rect(0, 0, width, 4, 0.22f, 0.86f, 0.72f);
    text(left, 26, "HARMONIC", 3, 0.88f, 0.94f, 0.96f);
    text(left + 186, 34, view == View::graphs ? (bundle.sources.empty() ? "/ MIX INSPECTOR" : "/ SOURCE INSPECTOR") :
        view == View::controls ? "/ SCENE CONTROLS" :
        (view == View::combined ? "/ PROJECTM + GRAPHS" : "/ PROJECTM"), 1.5f, 0.43f, 0.56f, 0.65f);
    unicode_text(left, 63, bundle.audio_path.stem().string(), 21, span - 240, 0.85f, 0.9f, 0.94f);
    text(width - 240, 70, time_text(seconds) + " / " + time_text(bundle.duration()), 2, 0.25f, 0.88f, 0.75f);
    if (!playlist_label_.empty())
        text(width - 240, 38, "TRACK " + playlist_label_ + "  PGUP/PGDN", 1.3f, 0.43f, 0.56f, 0.65f);
    const double feature_time = std::clamp(seconds + offset, 0.0, static_cast<double>(bundle.sample_count - 1) / sample_rate);
    const float rms = bundle.interpolate(bundle.rms, feature_time);
    const float peak = bundle.interpolate(bundle.peak, feature_time);
    const float onset = std::clamp(bundle.interpolate(bundle.onset, feature_time) / bundle.onset_scale, 0.0f, 1.0f);
    text(left, 109, "RMS " + number(20 * std::log10(std::max(1e-6f, rms))) + " DBFS", 1.5f, 0.51f, 0.65f, 0.73f);
    text(left + 210, 109, "PEAK " + number(20 * std::log10(std::max(1e-6f, peak))) + " DBFS", 1.5f, 0.51f, 0.65f, 0.73f);
    text(left + 440, 109, "ONSET", 1.5f, 0.51f, 0.65f, 0.73f);
    rect(left + 502, 108, 95, 12, 0.09f, 0.15f, 0.2f);
    rect(left + 502, 108, 95 * onset, 12, 0.96f, 0.65f, 0.32f);
    text(width - 270, 109, "OFFSET " + number(offset * 1000, 0) + " MS" +
         (offset_label_.empty() ? "" : " " + offset_label_), 1.5f, 0.51f, 0.65f, 0.73f);

    if (view == View::controls) controls_panel(seconds + offset, left, span);
    if (view == View::graphs || view == View::combined) {
        constexpr float top = 154, graph_height = 270;
        rect(left - 14, top - 16, span + 28, graph_height + 57, 0.046f, 0.072f, 0.1f,
             view == View::combined ? 0.7f : 1.0f);
        for (int line = 0; line <= 3; ++line) {
            const float y = top + line * graph_height / 3;
            rect(left, y, span, 1, 0.1f, 0.15f, 0.2f);
        }
        const float mix_span = bundle.sources.empty() ? span : span * 0.47f;
        if (!bundle.sources.empty()) text(left, top + 6, "ORIGINAL MIX", 1.3f, 0.65f, 0.77f, 0.83f);
        const auto spectrum = bundle.spectrum_at(feature_time);
        const float top_db = relative ? bundle.spectrum_top_db : 0;
        const float band_width = mix_span / bundle.bands;
        for (int i = 0; i < bundle.bands; ++i) {
            const float db = 20 * std::log10(std::max(1e-12f, spectrum[i]));
            const float amount = std::clamp((db - (top_db - 70)) / 70, 0.0f, 1.0f);
            const float color = static_cast<float>(i) / bundle.bands;
            const float r = std::lerp(0.18f, 0.95f, color), g = std::lerp(0.82f, 0.64f, color);
            const float b = std::lerp(0.76f, 0.37f, color);
            rect(left + i * band_width + 1, top + graph_height * (1 - amount), std::max(1.0f, band_width - 3), graph_height * amount, r, g, b);
        }
        for (float frequency : {20.0f, 100.0f, 1000.0f, 10000.0f, 24000.0f}) {
            if (!bundle.sources.empty() && frequency == 10000.0f) continue;
            const float fraction = std::log(frequency / 20) / std::log(24000.0f / 20);
            const auto label = frequency >= 1000 ? number(frequency / 1000, 0) + " KHZ" : number(frequency, 0) + " HZ";
            text(std::clamp(left + fraction * mix_span - 15, left, left + mix_span - 72), 438, label, 1.4f, 0.4f, 0.54f, 0.62f);
        }
        if (!bundle.sources.empty()) {
            // One card per target: the presence-gated stream where one exists, unless raw is chosen.
            const std::string role = residuals_ ? "residual" : "target";
            bool any_gated = false;
            std::vector<const FeatureStream*> sources;
            for (const auto& source : bundle.sources) {
                if (source.role != role) continue;
                const FeatureStream* chosen = &source;
                for (const auto& other : bundle.sources)
                    if (other.target == source.target && other.role == "gated_" + role) {
                        any_gated = true;
                        if (!raw_) chosen = &other;
                    }
                sources.push_back(chosen);
            }
            const int cols = sources.size() > 4 ? 2 : 1;
            const int rows = (static_cast<int>(sources.size()) + cols - 1) / cols;
            const float x0 = left + mix_span + 28, available = span - mix_span - 28;
            const float card_width = available / cols, card_height = graph_height / rows;
            const std::array<std::array<float, 3>, 4> colors = {{{0.35f, 0.78f, 1.0f},
                {1.0f, 0.64f, 0.35f}, {0.73f, 0.56f, 1.0f}, {0.30f, 0.88f, 0.65f}}};
            for (std::size_t index = 0; index < sources.size(); ++index) {
                const auto& source = *sources[index];
                const auto& color = colors[index % colors.size()];
                const float x = x0 + (index % cols) * card_width;
                const float y = top + (index / cols) * card_height;
                const float w = card_width - 12, h = card_height - 8;
                rect(x, y, w, h, 0.035f, 0.055f, 0.08f, view == View::combined ? 0.8f : 1);
                // Presence belongs to the prompt, so only target cards show it. No stream: unknown.
                const auto* presence = residuals_ ? nullptr : bundle.presence_for(source.target);
                const auto max_label = static_cast<std::size_t>((w - (presence ? 140 : 16)) / 7.2f);
                const bool gated = source.role.rfind("gated_", 0) == 0;
                std::string label = source.target + (gated ? " / GATED" : "") + (residuals_ ? " / RESIDUAL" : " / TARGET");
                if (label.size() > max_label) label = label.substr(0, max_label - 3) + "...";
                text(x + 8, y + 5, label, 1.2f, color[0], color[1], color[2]);
                if (presence && presence->covers(feature_time)) {
                    const bool benchmarked = presence->reliability == "benchmarked";
                    const float dim = benchmarked ? 1.0f : 0.6f;
                    text(x + w - 118, y + 6, benchmarked ? "PRESENCE" : presence->reliability == "low_confidence" ?
                         "PRES LOW" : "PRES UNV", 1.0f, 0.51f * dim, 0.65f * dim, 0.73f * dim);
                    rect(x + w - 65, y + 6, 55, 7, 0.09f, 0.15f, 0.2f);
                    rect(x + w - 65, y + 6, std::clamp(presence->at(feature_time), 0.0f, 1.0f) * 55, 7,
                         color[0] * dim, color[1] * dim, color[2] * dim);
                    rect(x + w - 65 + 0.3f * 55, y + 4, 1, 11, 0.65f, 0.77f, 0.83f);  // Upstream default threshold.
                }
                if (!source.covers(feature_time)) {
                    text(x + 8, y + 22, "NO DATA / " + time_text(static_cast<double>(source.start_sample) / sample_rate) +
                        "-" + time_text(static_cast<double>(source.start_sample + source.sample_count) / sample_rate),
                        1.1f, 0.51f, 0.65f, 0.73f);
                    continue;
                }
                const float value = source.interpolate(source.rms, feature_time);
                text(x + 8, y + 20, "RMS " + number(20 * std::log10(std::max(1e-6f, value))) + " DBFS", 1.1f,
                     0.65f, 0.77f, 0.83f);
                text(x + w - 105, y + 20, "ONSET", 1.0f, 0.51f, 0.65f, 0.73f);
                rect(x + w - 65, y + 20, 55, 7, 0.09f, 0.15f, 0.2f);
                const float activity = std::clamp(source.interpolate(source.onset, feature_time) /
                    (relative ? bundle.onset_scale : 1), 0.0f, 1.0f);
                rect(x + w - 65, y + 20, activity * 55, 7, color[0], color[1], color[2]);
                // Separate the time axis from the frequency axis. Both use the mix's display scale.
                const float history_width = (w - 24) * 0.36f;
                const float spectrum_x = x + history_width + 20, spectrum_width = w - history_width - 28;
                const float bars_height = std::max(8.0f, h - 48), baseline = y + h - 15;
                const auto bands = source.spectrum_at(feature_time);
                const float bw = spectrum_width / source.bands;
                rect(spectrum_x - 5, y + 34, 1, bars_height, 0.12f, 0.18f, 0.24f);
                for (int band = 0; band < source.bands; ++band) {
                    const float db = 20 * std::log10(std::max(1e-12f, bands[band]));
                    const float amount = std::clamp((db - (top_db - 70)) / 70, 0.0f, 1.0f);
                    rect(spectrum_x + band * bw, baseline - amount * bars_height, std::max(1.0f, bw - 1),
                         amount * bars_height, color[0], color[1], color[2], 0.75f);
                }
                for (int col = 0; col < static_cast<int>(history_width); ++col) {
                    const double t = feature_time - 2.0 + 2.0 * col / std::max(1.0f, history_width - 1);
                    if (!source.covers(t)) continue;
                    const float rms_value = source.interpolate(source.rms, t);
                    const float amount = std::clamp(rms_value / (relative ? bundle.rms_scale : 1), 0.0f, 1.0f);
                    rect(x + 8 + col, baseline - amount * bars_height, 1, 2, color[0], color[1], color[2]);
                }
                if (h > 64) {
                    text(x + 8, y + h - 10, "LAST 2S", 0.9f, 0.43f, 0.56f, 0.65f);
                    text(spectrum_x, y + h - 10, "20 HZ - 24 KHZ", 0.9f, 0.43f, 0.56f, 0.65f);
                }
            }
            text(x0, 438, std::string(residuals_ ? "RESIDUALS / R SHOW TARGETS" : "INDEPENDENT TARGETS / R SHOW RESIDUALS") +
                 (any_gated ? (raw_ ? " / G GATED" : " / G RAW") : ""), 1.2f, 0.51f, 0.65f, 0.73f);
        }
    }

    if (!own_background) rect(left - 14, 464, span + 28, 141, 0.031f, 0.047f, 0.067f, 0.8f);
    text(left, 470, "TRACK ENVELOPE / CLICK TO SEEK", 1.4f, 0.51f, 0.65f, 0.73f);
    constexpr float envelope_top = 494, envelope_height = 105;
    rect(left, envelope_top, span, envelope_height, 0.046f, 0.072f, 0.1f, own_background ? 1.0f : 0.65f);
    const int columns = static_cast<int>(span);
    const float amplitude_scale = relative ? bundle.rms_scale : 1;
    for (int x = 0; x < columns; ++x) {
        const auto a = static_cast<std::size_t>(x) * bundle.rms.size() / columns;
        const auto b = std::min(bundle.rms.size(), std::max(a + 1, static_cast<std::size_t>(x + 1) * bundle.rms.size() / columns));
        const float value = *std::max_element(bundle.rms.begin() + a, bundle.rms.begin() + b);
        const float h = envelope_height * std::clamp(value / amplitude_scale, 0.0f, 1.0f);
        rect(left + x, envelope_top + envelope_height - h, 1, h, 0.15f, 0.47f, 0.46f);
    }
    if (!bundle.sources.empty()) {
        const auto& source = bundle.sources.front();
        const float begin = left + static_cast<float>(source.start_sample) / bundle.sample_count * span;
        const float end = left + static_cast<float>(source.start_sample + source.sample_count) / bundle.sample_count * span;
        rect(begin, envelope_top + envelope_height - 3, end - begin, 3, 0.73f, 0.56f, 1.0f);
    }
    const float playhead = left + static_cast<float>(seconds / bundle.duration()) * span;
    rect(playhead, envelope_top - 2, 2, envelope_height + 4, 0.87f, 0.96f, 0.94f);
    const float feature_head = left + static_cast<float>(feature_time / bundle.duration()) * span;
    if (std::abs(offset) >= 0.005) rect(feature_head, envelope_top, 1, envelope_height, 0.97f, 0.65f, 0.32f);

    rect(left, 625, 118, 38, 0.13f, 0.32f, 0.3f);
    text(left + 18, 637, paused ? "PLAY" : "PAUSE", 2, 0.79f, 0.97f, 0.89f);
    rect(left + 132, 625, 126, 38, 0.08f, 0.13f, 0.18f);
    text(left + 145, 637, "RESTART", 2, 0.65f, 0.77f, 0.83f);
    rect(left + 272, 625, 194, 38, 0.08f, 0.13f, 0.18f);
    text(left + 284, 637, relative ? "NORMALIZED" : "ABSOLUTE", 2, 0.65f, 0.77f, 0.83f);
    text(left + 492, 629, "SPACE PLAY/PAUSE   ARROWS SEEK", 1.3f, 0.43f, 0.56f, 0.65f);
    text(left + 492, 648, "N SCALE   ,/. OFFSET   HOME RESTART", 1.3f, 0.43f, 0.56f, 0.65f);
    if (lyrics_) {
        // Lyric time: the displayed audio time plus the output offset, less the lyric correction.
        const double lyric_time = seconds + offset - lyrics_offset_;
        const auto* line = lyrics_->at(lyric_time);
        const auto* next = lyrics_->after(lyric_time);
        if (line) unicode_text(left, 668, line->text, 23, span, 0.93f, 0.95f, 0.97f);
        if (next) unicode_text(left, 697, next->text, 16, span - 300, 0.43f, 0.56f, 0.65f);
        if (std::abs(lyrics_offset_) >= 0.0005 || !lyrics_label_.empty())
            text(width - left - 270, 700, "LYRICS " + std::string(lyrics_offset_ > 0 ? "+" : "") +
                 number(lyrics_offset_ * 1000, 0) + " MS" + (lyrics_label_.empty() ? "" : " " + lyrics_label_),
                 1.3f, 0.51f, 0.65f, 0.73f);
    } else {
        text(left, 690, view == View::controls ? "SCENE CONTROLS / P CHANGE PALETTE / V CHANGE VIEW" :
            view == View::graphs ? "ORIGINAL MIX / 48 KHZ STEREO / 64 LOG BANDS / 50 FRAMES PER SECOND" :
            (view == View::combined ? "ORIGINAL MIX / PROJECTM + GRAPHS / V CHANGE VIEW" :
                                     "ORIGINAL MIX / PROJECTM / V CHANGE VIEW"), 1.3f, 0.3f, 0.43f, 0.52f);
    }
    glUseProgram(program_);
    glUniform2f(resolution_, width, height);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, font_ ? font_->texture() : 0);
    glUniform1i(atlas_, 0);
    glBindVertexArray(vao_);
    glBindBuffer(GL_ARRAY_BUFFER, vbo_);
    glBufferData(GL_ARRAY_BUFFER, vertices_.size() * sizeof(Vertex), vertices_.data(), GL_STREAM_DRAW);
    glDrawArrays(GL_TRIANGLES, 0, static_cast<GLsizei>(vertices_.size()));
}

void Renderer::screenshot(const std::filesystem::path& path) {
    int width, height;
    SDL_GetWindowSizeInPixels(window_, &width, &height);
    std::vector<unsigned char> pixels(static_cast<std::size_t>(width) * height * 3);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glReadBuffer(GL_BACK);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, width, height, GL_RGB, GL_UNSIGNED_BYTE, pixels.data());
    std::ofstream out(path, std::ios::binary);
    if (!out) throw std::runtime_error("Cannot write screenshot: " + path.string());
    out << "P6\n" << width << ' ' << height << "\n255\n";
    for (int y = height - 1; y >= 0; --y)
        out.write(reinterpret_cast<const char*>(pixels.data() + static_cast<std::size_t>(y) * width * 3), width * 3);
    if (!out) throw std::runtime_error("Failed writing screenshot");
}

std::string Renderer::frame_checksum() {
    int width = 0, height = 0;
    SDL_GetWindowSizeInPixels(window_, &width, &height);
    std::vector<unsigned char> pixels(static_cast<std::size_t>(width) * height * 3);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glReadBuffer(GL_BACK);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, width, height, GL_RGB, GL_UNSIGNED_BYTE, pixels.data());
    if (glGetError() != GL_NO_ERROR) throw std::runtime_error("Could not read compositor framebuffer");
    return sha256(pixels.data(), pixels.size());
}
} // namespace harmonic
