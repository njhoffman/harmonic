#include "harmonic.hpp"

#include <SDL3/SDL_opengl.h>
#include <fontconfig/fontconfig.h>
#include <ft2build.h>
#include FT_FREETYPE_H

#include <algorithm>
#include <cmath>
#include <map>
#include <stdexcept>
#include <unordered_map>

namespace harmonic {
namespace {
constexpr int atlas_size = 2048;
constexpr int padding = 1;

std::string fc_string(FcPattern* pattern, const char* object) {
    FcChar8* value = nullptr;
    return FcPatternGetString(pattern, object, 0, &value) == FcResultMatch ? reinterpret_cast<char*>(value) : "";
}

int fc_int(FcPattern* pattern, const char* object) {
    int value = 0;
    return FcPatternGetInteger(pattern, object, 0, &value) == FcResultMatch ? value : 0;
}
} // namespace

std::vector<char32_t> utf8_codepoints(const std::string& text) {
    std::vector<char32_t> result;
    for (std::size_t i = 0; i < text.size();) {
        const auto byte = static_cast<unsigned char>(text[i]);
        int length = byte < 0x80 ? 1 : (byte >> 5) == 0x6 ? 2 : (byte >> 4) == 0xE ? 3 : (byte >> 3) == 0x1E ? 4 : 0;
        char32_t value = length == 1 ? byte : length == 2 ? byte & 0x1F : length == 3 ? byte & 0x0F : byte & 0x07;
        bool valid = length > 0 && i + length <= text.size();
        for (int k = 1; valid && k < length; ++k) {
            const auto next = static_cast<unsigned char>(text[i + k]);
            if ((next & 0xC0) != 0x80) valid = false;
            else value = (value << 6) | (next & 0x3F);
        }
        // Overlong forms, surrogates and out-of-range values are invalid too.
        static constexpr char32_t minimum[] = {0, 0, 0x80, 0x800, 0x10000};
        if (valid && (value < minimum[length] || value > 0x10FFFF || (value >= 0xD800 && value <= 0xDFFF))) valid = false;
        result.push_back(valid ? value : U'�');
        i += valid ? length : 1;
    }
    return result;
}

struct TextFont::Impl {
    FT_Library library = nullptr;
    std::vector<FT_Face> faces;                      // faces[0] is the primary sans-serif face
    std::map<std::pair<std::string, int>, int> face_by_file;
    std::unordered_map<char32_t, int> face_for;      // codepoint -> index into faces
    std::map<std::tuple<int, unsigned, int>, Glyph> glyphs;  // (face, glyph index, pixel size)
    GLuint texture = 0;
    int shelf_x = 0, shelf_y = 0, shelf_height = 0;
    std::string primary;

    int open(const std::string& file, int index) {
        const auto key = std::make_pair(file, index);
        if (const auto found = face_by_file.find(key); found != face_by_file.end()) return found->second;
        FT_Face face = nullptr;
        if (FT_New_Face(library, file.c_str(), index, &face) != 0) return -1;
        faces.push_back(face);
        return face_by_file[key] = static_cast<int>(faces.size()) - 1;
    }

    // fontconfig's best sans-serif face that has the character (cached per character).
    int face_of(char32_t codepoint) {
        if (const auto found = face_for.find(codepoint); found != face_for.end()) return found->second;
        int chosen = 0;
        if (FT_Get_Char_Index(faces[0], codepoint) == 0) {
            FcPattern* pattern = FcNameParse(reinterpret_cast<const FcChar8*>("sans-serif"));
            FcCharSet* set = FcCharSetCreate();
            FcCharSetAddChar(set, codepoint);
            FcPatternAddCharSet(pattern, FC_CHARSET, set);
            FcConfigSubstitute(nullptr, pattern, FcMatchPattern);
            FcDefaultSubstitute(pattern);
            FcResult result;
            if (FcPattern* match = FcFontMatch(nullptr, pattern, &result)) {
                const int face = open(fc_string(match, FC_FILE), fc_int(match, FC_INDEX));
                if (face >= 0 && FT_Get_Char_Index(faces[face], codepoint) != 0) chosen = face;
                FcPatternDestroy(match);
            }
            FcCharSetDestroy(set);
            FcPatternDestroy(pattern);
        }
        return face_for[codepoint] = chosen;
    }

    void clear_atlas() {
        glyphs.clear();
        shelf_x = shelf_y = shelf_height = 0;
        std::vector<unsigned char> zero(static_cast<std::size_t>(atlas_size) * atlas_size, 0);
        upload(0, 0, atlas_size, atlas_size, zero.data());
    }

    void upload(int x, int y, int w, int h, const unsigned char* pixels) {
        glBindTexture(GL_TEXTURE_2D, texture);
        glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
        glPixelStorei(GL_UNPACK_SKIP_ROWS, 0);
        glPixelStorei(GL_UNPACK_SKIP_PIXELS, 0);
        glTexSubImage2D(GL_TEXTURE_2D, 0, x, y, w, h, GL_RED, GL_UNSIGNED_BYTE, pixels);
    }
};

TextFont::TextFont() : impl_(std::make_unique<Impl>()) {
    if (!FcInit()) throw std::runtime_error("fontconfig did not initialize");
    if (FT_Init_FreeType(&impl_->library) != 0) throw std::runtime_error("FreeType did not initialize");
    FcPattern* pattern = FcNameParse(reinterpret_cast<const FcChar8*>("sans-serif"));
    FcConfigSubstitute(nullptr, pattern, FcMatchPattern);
    FcDefaultSubstitute(pattern);
    FcResult result;
    FcPattern* match = FcFontMatch(nullptr, pattern, &result);
    FcPatternDestroy(pattern);
    if (!match) throw std::runtime_error("fontconfig found no sans-serif font");
    impl_->primary = fc_string(match, FC_FILE);
    const int face = impl_->open(impl_->primary, fc_int(match, FC_INDEX));
    FcPatternDestroy(match);
    if (face != 0) throw std::runtime_error("FreeType cannot open " + impl_->primary);
    glGenTextures(1, &impl_->texture);
    glBindTexture(GL_TEXTURE_2D, impl_->texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, atlas_size, atlas_size, 0, GL_RED, GL_UNSIGNED_BYTE, nullptr);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    impl_->clear_atlas();
}

TextFont::~TextFont() {
    if (impl_->texture) glDeleteTextures(1, &impl_->texture);
    for (auto face : impl_->faces) FT_Done_Face(face);
    if (impl_->library) FT_Done_FreeType(impl_->library);
}

unsigned int TextFont::texture() const { return impl_->texture; }
const std::string& TextFont::primary_file() const { return impl_->primary; }

float TextFont::ascender(int pixel_size) {
    FT_Set_Pixel_Sizes(impl_->faces[0], 0, pixel_size);
    return static_cast<float>(impl_->faces[0]->size->metrics.ascender) / 64;
}

const TextFont::Glyph& TextFont::glyph(char32_t codepoint, int pixel_size) {
    auto& impl = *impl_;
    const int face_index = impl.face_of(codepoint);
    FT_Face face = impl.faces[face_index];
    FT_Set_Pixel_Sizes(face, 0, pixel_size);
    const unsigned index = FT_Get_Char_Index(face, codepoint);
    const auto key = std::make_tuple(face_index, index, pixel_size);
    if (const auto found = impl.glyphs.find(key); found != impl.glyphs.end()) return found->second;
    Glyph glyph;
    if (FT_Load_Glyph(face, index, FT_LOAD_RENDER | FT_LOAD_TARGET_LIGHT) == 0) {
        const auto& slot = *face->glyph;
        const auto& bitmap = slot.bitmap;
        glyph.advance = static_cast<float>(slot.advance.x) / 64;
        const int w = static_cast<int>(bitmap.width), h = static_cast<int>(bitmap.rows);
        if (w > 0 && h > 0 && bitmap.pixel_mode == FT_PIXEL_MODE_GRAY && w < atlas_size && h < atlas_size) {
            if (impl.shelf_x + w + padding > atlas_size) {
                impl.shelf_x = 0;
                impl.shelf_y += impl.shelf_height + padding;
                impl.shelf_height = 0;
            }
            if (impl.shelf_y + h + padding > atlas_size) {
                // Full: start over. Glyphs already placed this frame may draw wrongly for one frame.
                impl.clear_atlas();
                return this->glyph(codepoint, pixel_size);
            }
            std::vector<unsigned char> pixels(static_cast<std::size_t>(w) * h);
            for (int row = 0; row < h; ++row)
                std::copy_n(bitmap.buffer + static_cast<std::ptrdiff_t>(row) * bitmap.pitch, w, pixels.begin() + row * w);
            impl.upload(impl.shelf_x, impl.shelf_y, w, h, pixels.data());
            glyph.left = static_cast<float>(slot.bitmap_left);
            glyph.top = static_cast<float>(slot.bitmap_top);
            glyph.width = static_cast<float>(w);
            glyph.height = static_cast<float>(h);
            glyph.u0 = static_cast<float>(impl.shelf_x) / atlas_size;
            glyph.v0 = static_cast<float>(impl.shelf_y) / atlas_size;
            glyph.u1 = static_cast<float>(impl.shelf_x + w) / atlas_size;
            glyph.v1 = static_cast<float>(impl.shelf_y + h) / atlas_size;
            impl.shelf_x += w + padding;
            impl.shelf_height = std::max(impl.shelf_height, h);
        }
    }
    return impl.glyphs[key] = glyph;
}
} // namespace harmonic
