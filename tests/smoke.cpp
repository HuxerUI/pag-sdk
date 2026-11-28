#include <pag/pag.h>

#include <array>
#include <cstdint>
#include <cstdio>

#ifdef __EMSCRIPTEN__
#include <emscripten.h>
#include <emscripten/bind.h>
#include <emscripten/html5.h>
#include <string>

std::string ConsumerEcho(std::string text) { return text; }

EMSCRIPTEN_BINDINGS(pag_sdk_consumer) {
  emscripten::function("pagSdkConsumerEcho", &ConsumerEcho);
}
#ifdef PAG_TEST_FONT
EM_JS(int, LoadTestFont, (), {
  const request = new XMLHttpRequest();
  request.open("GET", "pag-test.ttf", false);
  request.overrideMimeType("text/plain; charset=x-user-defined");
  request.send();
  if (request.status !== 200) return 0;
  FS.writeFile("/pag-test.ttf", Uint8Array.from(request.responseText, value => value.charCodeAt(0)));
  return 1;
});
#endif
#endif

namespace {

int fail(const char* message) {
  std::fprintf(stderr, "PAG SDK smoke test: %s\n", message);
  return 1;
}

}  // namespace

int main() {
#ifdef __EMSCRIPTEN__
  EmscriptenWebGLContextAttributes attributes;
  emscripten_webgl_init_context_attributes(&attributes);
  attributes.majorVersion = 2;
  attributes.stencil = true;
  const auto context = emscripten_webgl_create_context("#canvas", &attributes);
  if (context <= 0 || emscripten_webgl_make_context_current(context) != EMSCRIPTEN_RESULT_SUCCESS)
    return fail("could not create and activate a WebGL 2 context");
#endif
  const auto surface = pag::PAGSurface::MakeOffscreen(16, 16);
  const auto composition = pag::PAGComposition::Make(16, 16);
  const auto solid = pag::PAGSolidLayer::Make(1000000, 16, 16, {255, 0, 0}, 255);
  if (!surface || !composition || !solid || !composition->addLayer(solid))
    return fail("could not create the test surface and composition");
  pag::PAGPlayer player;
  player.setComposition(composition);
  player.setSurface(surface);
  player.setProgress(0.5);
  if (!player.flush()) return fail("could not render the composition");
  std::array<std::uint8_t, 16 * 16 * 4> pixels{};
  if (!surface->readPixels(pag::ColorType::RGBA_8888, pag::AlphaType::Premultiplied, pixels.data(), 16 * 4))
    return fail("could not read the rendered pixels");
  if (pixels[0] < 240 || pixels[1] > 15 || pixels[2] > 15 || pixels[3] < 240)
    return fail("rendered pixel did not match the expected red");
#ifdef __EMSCRIPTEN__
  std::string family = "Arial";
  std::string style;
#ifdef PAG_TEST_FONT
  if (!LoadTestFont()) return fail("could not load the test font into the Web filesystem");
  const auto font = pag::PAGFont::RegisterFont("/pag-test.ttf", 0, "PAG SDK Test", "Regular");
  if (font.fontFamily.empty()) return fail("could not register a packaged font");
  family = font.fontFamily;
  style = font.fontStyle;
#endif
  const auto text = pag::PAGTextLayer::Make(1000000, "A", 12, family, style);
  if (!text || !composition->addLayer(text)) return fail("could not add a browser text layer");
  text->setFillColor({0, 255, 0});
  if (!player.flush() ||
      !surface->readPixels(pag::ColorType::RGBA_8888, pag::AlphaType::Premultiplied, pixels.data(), 16 * 4))
    return fail("could not render browser text");
  bool foundText = false;
  for (size_t offset = 0; offset < pixels.size(); offset += 4) {
    if (pixels[offset + 1] > 128) {
      foundText = true;
      break;
    }
  }
  if (!foundText) return fail("browser text did not reach the output");
#endif
  std::puts("PAG_SDK_RENDER_OK");
  return 0;
}
