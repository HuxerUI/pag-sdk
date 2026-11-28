#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
TARGETS = (
    "windows-x86_64", "linux-x86_64", "linux-arm64", "macos-x86_64", "macos-arm64",
    "android-x86_64", "android-arm64-v8a", "ios-device-arm64", "ios-simulator-arm64",
    "ios-simulator-x86_64", "web-wasm32",
)


def run(*args, cwd=None, env=None):
    subprocess.run([os.fspath(arg) for arg in args], cwd=cwd, env=env, check=True)


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(definition, file):
    if file.is_file() and digest(file) == definition["sha256"]:
        return file
    pending = file.with_suffix(".part")
    for attempt in range(3):
        try:
            request = urllib.request.Request(definition["url"], headers={"User-Agent": "HuxerUI PAG SDK"})
            with urllib.request.urlopen(request, timeout=60) as source, pending.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            if digest(pending) != definition["sha256"]:
                raise ValueError(f"SHA-256 mismatch for {definition['url']}")
            pending.replace(file)
            return file
        except (OSError, ValueError):
            if attempt == 2:
                raise
        finally:
            pending.unlink(missing_ok=True)


def verify_revision(source):
    sha = LOCK["libpag_revision"]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if head != sha:
        raise ValueError(f"{source} is at {head}, expected {sha}")


def prepare_source(work):
    sha = LOCK["libpag_revision"]
    source = work / f"libpag-{sha[:12]}"
    network = os.environ.copy()
    network.setdefault("GIT_HTTP_LOW_SPEED_LIMIT", "1024")
    network.setdefault("GIT_HTTP_LOW_SPEED_TIME", "60")
    if not (source / ".git").is_dir():
        run("git", "init", source)
    if not (source / "CMakeLists.txt").is_file():
        run("git", "fetch", "--depth", "1", "https://github.com/Tencent/libpag.git", sha, cwd=source, env=network)
        # This checkout only builds the C++ library. Its LFS files are viewer assets and prebuilt decoders.
        run("git", "checkout", "--detach", "FETCH_HEAD", cwd=source, env={**network, "GIT_LFS_SKIP_SMUDGE": "1"})
    verify_revision(source)
    stamp = source / ".huxer-depsync"
    if not stamp.exists():
        npm = "npx.cmd" if os.name == "nt" else "npx"
        for attempt in range(3):
            try:
                run(npm, "--yes", f"--package=depsync@{LOCK['depsync']}", "depsync", cwd=source, env=network)
                break
            except subprocess.CalledProcessError:
                if attempt == 2:
                    raise
        stamp.write_text(LOCK["depsync"], encoding="utf-8")
    return source


def msvc_environment():
    if os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64" and os.environ.get("LIB"):
        return os.environ.copy()
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    install = subprocess.check_output(
        [str(vswhere), "-latest", "-products", "*", "-requires",
         "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
        text=True,
    ).strip()
    setup = Path(install) / "VC/Auxiliary/Build/vcvars64.bat"
    if not install or not setup.is_file():
        raise ValueError("Install the Visual Studio x64 C++ toolchain and Windows SDK")
    output = subprocess.check_output([str(ROOT / "cmake/msvc-env.cmd"), str(setup)],
                                     encoding="mbcs", errors="replace")
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line and not line.startswith("="))


def native_build(target, source, work, jobs, config="Release"):
    host = platform.system()
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
    os_name, arch = target.split("-", 1)
    current = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}[host]
    if os_name in ("windows", "linux", "macos") and (current != os_name or machine != arch):
        raise ValueError(f"Build {target} on a matching native host")
    if os_name == "ios" and host != "Darwin":
        raise ValueError("Build iOS SDKs on macOS with Xcode")
    configure = ["cmake"]
    options = ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"]
    environment = os.environ.copy()
    if os_name == "windows":
        options = ["-G", "Visual Studio 18 2026", "-A", "x64",
                   f"-DCMAKE_CONFIGURATION_TYPES={config}", f"-DCMAKE_BUILD_TYPE={config}"]
        environment = msvc_environment()
    elif os_name == "macos":
        options += [f"-DCMAKE_OSX_ARCHITECTURES={arch}", "-DCMAKE_OSX_DEPLOYMENT_TARGET=12.0"]
    elif os_name == "ios":
        sdk = {"ios-device-arm64": "OS64", "ios-simulator-arm64": "SIMULATORARM64",
               "ios-simulator-x86_64": "SIMULATOR64"}[target]
        options += [f"-DCMAKE_TOOLCHAIN_FILE={source / 'third_party/vendor_tools/ios.toolchain.cmake'}",
                    f"-DPLATFORM={sdk}", "-DDEPLOYMENT_TARGET=15.0", "-DENABLE_BITCODE=OFF"]
    elif os_name == "web":
        compiler = subprocess.check_output(["emcc", "--version"], text=True)
        if LOCK["emscripten"] not in compiler:
            raise ValueError(f"Activate Emscripten {LOCK['emscripten']}")
        configure.insert(0, "emcmake")
    build = work / (target if config == "Release" else f"{target}-{config.lower()}")
    environment.setdefault("CMAKE_POLICY_VERSION_MINIMUM", "3.5")
    run(*configure, "-S", ROOT / "cmake", "-B", build, f"-DPAG_SOURCE={source.as_posix()}", *options,
        env=environment)
    run("cmake", "--build", build, "--config", config, "--target", "pag", "--parallel", str(jobs),
        env=environment)
    binary, linker, kind = (build / f"sdk-{config}.txt").read_text(encoding="utf-8").splitlines()
    return Path(binary), Path(linker), kind


def copy_entry(archive, entry, dest):
    with archive.open(entry) as source, dest.open("wb") as output:
        shutil.copyfileobj(source, output)


def android_package(target, stage, work):
    android = LOCK["android"]
    headers = download(android["headers"], work / "libpag-android-headers.zip")
    aar = download(android["aar"], work / "libpag-android.aar")
    notice = download(android["notice"], work / "libpag-android-notice.txt")
    with zipfile.ZipFile(headers) as archive:
        entries = [name for name in archive.namelist()
                   if name.startswith("include/pag/") and not name.startswith("include/pag/c/")]
        archive.extractall(stage, entries)
    abi = target.removeprefix("android-")
    with zipfile.ZipFile(aar) as archive:
        for name in ("libpag.so", "libffavc.so"):
            copy_entry(archive, f"jni/{abi}/{name}", stage / "lib" / name)
        copy_entry(archive, "classes.jar", stage / "lib/pag-android-runtime.jar")
    shutil.copyfile(notice, stage / "NOTICE.txt")
    return "lib/libpag.so", "", "SHARED", f"v{android['version']}", "opengl-es"


def native_package(target, stage, source, work, jobs):
    binary, linker, kind = native_build(target, source, work, jobs)
    shutil.copytree(source / "include/pag", stage / "include/pag",
                    ignore=shutil.ignore_patterns("c"))
    shutil.copyfile(source / "LICENSE.txt", stage / "NOTICE.txt")
    shutil.copyfile(binary, stage / "lib" / binary.name)
    import_lib = ""
    if target.startswith("windows-"):
        shutil.copyfile(linker, stage / "lib" / linker.name)
        import_lib = f"lib/{linker.name}"
        debug_binary, debug_linker, _ = native_build(target, source, work, jobs, config="Debug")
        debug_dir = stage / "lib/debug"
        debug_dir.mkdir()
        shutil.copyfile(debug_binary, debug_dir / binary.name)
        shutil.copyfile(debug_linker, debug_dir / linker.name)
    if target.startswith(("macos-", "ios-")):
        backend = "metal"
    elif target.startswith("windows-"):
        backend = "d3d12"
    elif target == "web-wasm32":
        backend = "webgl2"
        tgfx = source / "third_party/tgfx"
        npm = "npx.cmd" if os.name == "nt" else "npx"
        run(npm, "--yes", f"--package=esbuild@{LOCK['esbuild']}", "esbuild",
            tgfx / "web/src/binding.ts", "--bundle", "--format=iife", "--global-name=HuxerPAGHost",
            "--platform=browser", "--legal-comments=eof", f"--outfile={stage / 'lib/huxer-pag-web-host.js'}")
        with (stage / "lib/huxer-pag-web-host.js").open("a", encoding="utf-8") as host:
            host.write("\n" + (ROOT / "cmake/pag-web-init.js").read_text(encoding="utf-8"))
        shutil.copyfile(tgfx / "LICENSE.txt", stage / "TGFX-LICENSE.txt")
    else:
        backend = "egl"
    return f"lib/{binary.name}", import_lib, kind.removesuffix("_LIBRARY"), LOCK["libpag_revision"], backend


def write_config(stage, target, binary, import_lib, kind, backend):
    replacements = {
        "@TARGET@": target, "@BINARY@": binary, "@IMPORT_LIB@": import_lib, "@KIND@": kind,
        "@VERSION@": LOCK["version"], "@BACKEND@": backend,
        "@EMSCRIPTEN@": LOCK["emscripten"] if target == "web-wasm32" else "",
    }
    content = (ROOT / "cmake/HuxerPAGConfig.cmake.in").read_text(encoding="utf-8")
    for key, value in replacements.items():
        content = content.replace(key, value)
    destination = stage / "lib/cmake/HuxerPAG/HuxerPAGConfig.cmake"
    destination.parent.mkdir(parents=True)
    destination.write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Build or prepare a pinned C++ PAG SDK")
    parser.add_argument("target", choices=TARGETS)
    parser.add_argument("--work", type=Path, default=ROOT / "build")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--source", type=Path, help="A synchronized checkout at the locked upstream revision")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 6))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.target
    with tempfile.TemporaryDirectory(dir=work) as temporary:
        stage = Path(temporary)
        (stage / "lib").mkdir()
        if target.startswith("android-"):
            binary, import_lib, kind, source_version, backend = android_package(target, stage, work)
        else:
            source = args.source.resolve() if args.source else prepare_source(work)
            if args.source:
                verify_revision(source)
            if not (source / "third_party/vendor_tools/vendor.cmake").is_file():
                raise ValueError("Synchronize the upstream source dependencies before using --source")
            binary, import_lib, kind, source_version, backend = native_package(target, stage, source, work, args.jobs)
        write_config(stage, target, binary, import_lib, kind, backend)
        (stage / "sdk.json").write_text(json.dumps({
            "version": LOCK["version"], "upstream": source_version, "target": target, "backend": backend,
            "android_runtime_jar": target.startswith("android-"),
        }, indent=2) + "\n", encoding="utf-8")
        archive = args.output / f"huxer-pag-{LOCK['version']}-{target}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            for file in sorted(stage.rglob("*")):
                if file.is_file():
                    output.write(file, file.relative_to(stage).as_posix())
        print(f"{archive}  SHA-256 {digest(archive)}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"PAG SDK: {error}") from error
