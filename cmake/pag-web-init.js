{
  const expose = (name, read) => {
    if (Object.prototype.hasOwnProperty.call(Module, name)) return;
    Object.defineProperty(Module, name, {
      configurable: true,
      get: read,
      set(value) {
        Object.defineProperty(Module, name, {configurable: true, writable: true, value});
      }
    });
  };
  expose("GL", () => GL);
  expose("HEAPU8", () => HEAPU8);
  HuxerPAGHost.TGFXBind(Module);
}
