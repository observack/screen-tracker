"""App icons come from the apps on this Mac, website icons from Chrome's own cache. Nothing is downloaded."""
import base64
import hashlib
import os
import plistlib
import re
import subprocess
import tempfile
import threading

PNG = b"\x89PNG\r\n\x1a\n"
PLACES = ("/Applications", "/System/Applications", "/System/Applications/Utilities", "/System/Library/CoreServices",
          os.path.expanduser("~/Applications"))
DRAW = """ObjC.import('AppKit');
function run(argv) {
  const image = $.NSWorkspace.sharedWorkspace.iconForFile(argv[0]);
  const rep = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation);
  rep.representationUsingTypeProperties(4, $.NSDictionary.dictionary).writeToFileAtomically(argv[1], true);
}"""


class Icons:
    def __init__(self, folder):
        self.folder, self.paths, self.tried, self.lock = folder, {}, set(), threading.Lock()
        if folder:
            os.makedirs(folder, mode=0o700, exist_ok=True)

    def file(self, kind, name):
        return os.path.join(self.folder, f"{kind}-{hashlib.sha256(name.encode()).hexdigest()[:24]}.png")

    def get(self, kind, name):
        if not self.folder:
            return None
        path = self.file(kind, name)
        with self.lock:
            if kind == "app" and not os.path.exists(path) and name not in self.tried:
                self.tried.add(name)
                self.make(name, path)
        try:
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            return None

    def learn(self, name, bundle):
        if bundle and self.paths.get(name) != bundle:
            self.paths[name] = bundle
            self.tried.discard(name)

    def make(self, name, out):
        guess = [] if "/" in name else [os.path.join(p, name + ".app") for p in PLACES]
        app = next((p for p in [self.paths.get(name), *guess] if p and os.path.isdir(p)), None)
        if not app:
            return
        with tempfile.TemporaryDirectory() as tmp:
            big = os.path.join(tmp, "icon.png")
            try:
                subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", DRAW, app, big], timeout=10, capture_output=True)
                source = big if os.path.exists(big) else self.icns(app)
                if source:
                    small = os.path.join(tmp, "small.png")
                    subprocess.run(["/usr/bin/sips", "-s", "format", "png", "-Z", "64", source, "--out", small],
                                   timeout=10, capture_output=True)
                    with open(small, "rb") as f:
                        self.save(out, f.read())
            except (OSError, subprocess.SubprocessError, ValueError):
                pass

    @staticmethod
    def icns(app):
        with open(os.path.join(app, "Contents/Info.plist"), "rb") as f:
            name = plistlib.load(f).get("CFBundleIconFile", "")
        path = os.path.join(app, "Contents/Resources", os.path.basename(name))
        return next((p for p in (path, path + ".icns") if name and os.path.isfile(p)), None)

    @staticmethod
    def save(out, data):
        if data.startswith(PNG):
            with open(out, "wb") as f:
                f.write(data)

    def add_site(self, domain, url):
        m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]{20,60000})", url)
        if m and self.folder:
            self.save(self.file("site", domain), base64.b64decode(m[1]))
