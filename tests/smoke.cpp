#include <pag/pag.h>

#include <array>
#include <cstdint>
#include <cstdio>

int main() {
  const auto surface = pag::PAGSurface::MakeOffscreen(16, 16);
  const auto composition = pag::PAGComposition::Make(16, 16);
  const auto solid = pag::PAGSolidLayer::Make(1000000, 16, 16, {255, 0, 0}, 255);
  if (!surface || !composition || !solid || !composition->addLayer(solid)) return 1;
  pag::PAGPlayer player;
  player.setComposition(composition);
  player.setSurface(surface);
  player.setProgress(0.5);
  if (!player.flush()) return 2;
  std::array<std::uint8_t, 16 * 16 * 4> pixels{};
  if (!surface->readPixels(pag::ColorType::RGBA_8888, pag::AlphaType::Premultiplied, pixels.data(), 16 * 4))
    return 3;
  if (pixels[0] < 240 || pixels[1] > 15 || pixels[2] > 15 || pixels[3] < 240) return 4;
  std::puts("PAG_SDK_RENDER_OK");
  return 0;
}
