#include "platform/Platform.h"

namespace pag {

const Platform* Platform::Current() {
  static const Platform platform;
  return &platform;
}

}  // namespace pag
