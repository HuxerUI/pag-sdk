#import <Metal/Metal.h>

#include <pag/pag.h>

#include <array>
#include <cstdint>
#include <cstdio>

int main() {
  @autoreleasepool {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) {
      std::puts("Metal device unavailable");
      return 77;
    }
    auto* descriptor = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                                         width:16
                                                                        height:16
                                                                     mipmapped:NO];
    descriptor.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
    id<MTLTexture> source = [device newTextureWithDescriptor:descriptor];
    id<MTLTexture> destination = [device newTextureWithDescriptor:descriptor];
    if (!source || !destination) return 1;
    const auto sourceTexture = pag::BackendTexture(pag::MtlTextureInfo{(__bridge void*)source}, 16, 16);
    const auto destinationTexture = pag::BackendTexture(pag::MtlTextureInfo{(__bridge void*)destination}, 16, 16);
    const auto sourceSurface = pag::PAGSurface::MakeFrom(sourceTexture, pag::ImageOrigin::TopLeft);
    const auto destinationSurface = pag::PAGSurface::MakeFrom(destinationTexture, pag::ImageOrigin::TopLeft);
    if (!sourceSurface || !destinationSurface) return 2;

    auto sourceComposition = pag::PAGComposition::Make(16, 16);
    sourceComposition->addLayer(pag::PAGSolidLayer::Make(1000000, 16, 16, {255, 0, 0}, 255));
    pag::PAGPlayer sourcePlayer;
    sourcePlayer.setComposition(sourceComposition);
    sourcePlayer.setSurface(sourceSurface);
    if (!sourcePlayer.flush()) return 3;
    std::array<std::uint8_t, 16 * 16 * 4> pixels{};
    if (!sourceSurface->readPixels(pag::ColorType::RGBA_8888, pag::AlphaType::Premultiplied,
                                   pixels.data(), 16 * 4))
      return 4;

    const auto image = pag::PAGImage::FromTexture(sourceTexture, pag::ImageOrigin::TopLeft);
    if (!image) return 5;
    auto layer = pag::PAGImageLayer::Make(16, 16, 1000000);
    auto destinationComposition = pag::PAGComposition::Make(16, 16);
    layer->setImage(image);
    destinationComposition->addLayer(layer);
    pag::PAGPlayer destinationPlayer;
    destinationPlayer.setComposition(destinationComposition);
    destinationPlayer.setSurface(destinationSurface);
    if (!destinationPlayer.flush()) return 6;
    pixels.fill(0);
    if (!destinationSurface->readPixels(pag::ColorType::RGBA_8888, pag::AlphaType::Premultiplied,
                                        pixels.data(), 16 * 4))
      return 7;
    if (pixels[0] < 240 || pixels[1] > 15 || pixels[2] > 15 || pixels[3] < 240) return 8;
    std::puts("PAG_SDK_METAL_OK");
    return 0;
  }
}
