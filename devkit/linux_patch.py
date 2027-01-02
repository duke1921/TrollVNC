import pathlib, plistlib

# 1. Swift 5.8 compat in TaskProcess+ObjC.swift
p = pathlib.Path("app/TrollVNC/TrollVNC/TaskProcess+ObjC.swift")
t = p.read_text(encoding="utf-8")

old1 = """    let cocoaError: CocoaError.Code = if reading {
        switch posixErrno {
        case EFBIG: .fileReadTooLarge
        case ENOENT: .fileReadNoSuchFile
        case EPERM, EACCES: .fileReadNoPermission
        case ENAMETOOLONG: .fileReadUnknown
        default: .fileReadUnknown
        }
    } else {
        switch posixErrno {
        case ENOENT: .fileNoSuchFile
        case EPERM, EACCES: .fileWriteNoPermission
        case ENAMETOOLONG: .fileWriteInvalidFileName
        case EDQUOT, ENOSPC: .fileWriteOutOfSpace
        case EROFS: .fileWriteVolumeReadOnly
        case EEXIST: .fileWriteFileExists
        default: .fileWriteUnknown
        }
    }"""

new1 = """    let cocoaError: Int
    if reading {
        switch posixErrno {
        case EFBIG: cocoaError = NSFileReadTooLargeError
        case ENOENT: cocoaError = NSFileReadNoSuchFileError
        case EPERM, EACCES: cocoaError = NSFileReadNoPermissionError
        case ENAMETOOLONG: cocoaError = NSFileReadUnknownError
        default: cocoaError = NSFileReadUnknownError
        }
    } else {
        switch posixErrno {
        case ENOENT: cocoaError = NSFileNoSuchFileError
        case EPERM, EACCES: cocoaError = NSFileWriteNoPermissionError
        case ENAMETOOLONG: cocoaError = NSFileWriteInvalidFileNameError
        case EDQUOT, ENOSPC: cocoaError = NSFileWriteOutOfSpaceError
        case EROFS: cocoaError = NSFileWriteVolumeReadOnlyError
        case EEXIST: cocoaError = NSFileWriteFileExistsError
        default: cocoaError = NSFileWriteUnknownError
        }
    }"""

old2 = """        let env: [String: String] = if let e = environment {
            e
        } else {
            ProcessInfo.processInfo.environment
        }"""

new2 = "        let env: [String: String] = environment ?? ProcessInfo.processInfo.environment"

assert old1 in t, "old1 not found"
assert old2 in t, "old2 not found"
t = t.replace(old1, new1, 1).replace(old2, new2, 1)
t = t.replace("code: cocoaError.rawValue", "code: cocoaError")
t = t.replace("CocoaError.fileReadInvalidFileName.rawValue", "NSFileReadInvalidFileNameError")
t = t.replace("switch CocoaError.Code(rawValue: nserror.code)", "switch nserror.code")
t = t.replace("case .fileReadNoSuchFile:", "case NSFileReadNoSuchFileError:")
t = t.replace("case .fileReadNoPermission:", "case NSFileReadNoPermissionError:")
assert "CocoaError.Code" not in t and "CocoaError.file" not in t, "iOS 15-incompatible CocoaError API reference remains"
assert ": URL" not in t and "= URL(" not in t, "iOS 15-incompatible Swift URL value-type reference remains"
assert "private static func initialCurrentDirectoryPath()" in t, "getcwd initializer repair is missing"
assert "FileManager.default.currentDirectoryPath" not in t, "eager FileManager current-directory lookup remains"
assert "_standardInputExplicitlySet" in t and "_standardOutputExplicitlySet" in t and "_standardErrorExplicitlySet" in t, "lazy standard-handle repair is missing"
assert "var standardInput: Any? = FileHandle.standardInput" not in t and "var standardOutput: Any? = FileHandle.standardOutput" not in t and "var standardError: Any? = FileHandle.standardError" not in t, "eager standard-handle initializer remains"
p.write_text(t, encoding="utf-8")

# 2. Wire SceneDelegate programmatically (no ibtool/Main.storyboardc on Linux)
sd_path = pathlib.Path("app/TrollVNC/TrollVNC/SceneDelegate.m")
sd = sd_path.read_text(encoding="utf-8")
sd = sd.replace(
    '#import "SceneDelegate.h"',
    '#import "SceneDelegate.h"\n#import "TVNCRootListController.h"\n#import "TVNCViewController.h"',
    1,
)
anchor = "    // `application:configurationForConnectingSceneSession` instead)."
inject = anchor + """
    if (![scene isKindOfClass:[UIWindowScene class]]) return;
    UIWindowScene *ws = (UIWindowScene *)scene;
    UIWindow *win = [[UIWindow alloc] initWithWindowScene:ws];
    TVNCRootListController *root = [[TVNCRootListController alloc] init];
    TVNCViewController *nav = [[TVNCViewController alloc] initWithRootViewController:root];
    win.rootViewController = nav;
    self.window = win;
    [win makeKeyAndVisible];"""
assert anchor in sd, "SceneDelegate anchor not found"
sd_path.write_text(sd.replace(anchor, inject, 1), encoding="utf-8")

# 3. Complete Info.plist (Xcode GENERATE_INFOPLIST_FILE keys)
info_dir = pathlib.Path("app/TrollVNC/Resources")
info_dir.mkdir(parents=True, exist_ok=True)
with open("app/TrollVNC/TrollVNC/Info.plist", "rb") as f:
    pl = plistlib.load(f)
pl.update({
    "CFBundleDevelopmentRegion": "en",
    "CFBundleDisplayName": "TrollVNC",
    "CFBundleExecutable": "TrollVNC",
    "CFBundleIdentifier": "com.82flex.trollvnc",
    "CFBundleInfoDictionaryVersion": "6.0",
    "CFBundleName": "TrollVNC",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "3.2-272",
    "CFBundleVersion": "272",
    "LSRequiresIPhoneOS": True,
    "MinimumOSVersion": "15.0",
    "UIDeviceFamily": [1, 2],
    "UIRequiredDeviceCapabilities": ["arm64"],
    "UISupportedInterfaceOrientations": [
        "UIInterfaceOrientationPortrait",
        "UIInterfaceOrientationLandscapeLeft",
        "UIInterfaceOrientationLandscapeRight",
    ],
})
# Remove storyboard reference since Main.storyboardc is not compiled on Linux
for cfg in pl.get("UIApplicationSceneManifest", {}).get("UISceneConfigurations", {}).get("UIWindowSceneSessionRoleApplication", []):
    cfg.pop("UISceneStoryboardFile", None)
with open(info_dir / "Info.plist", "wb") as f:
    plistlib.dump(pl, f)

# 4. Pure Theos application.mk Makefile
makefile = """ARCHS := arm64
TARGET := iphone:clang:16.5:15.0
GO_EASY_ON_ME := 1
include $(THEOS)/makefiles/common.mk
APPLICATION_NAME = TrollVNC
TrollVNC_FILES = $(wildcard TrollVNC/*.m) TrollVNC/TaskProcess+ObjC.swift
TrollVNC_CFLAGS = -fobjc-arc -Wno-unused-variable -Wno-unused-but-set-variable -Wno-deprecated-declarations -DTHEBOOTSTRAP=1 -DTHEOS_PACKAGE_SCHEME=\\"bootstrap\\" -DPACKAGE_VERSION=\\"$(PACKAGE_VERSION)\\" -I../../include-spi -ITrollVNC
TrollVNC_SWIFTFLAGS = -DTHEBOOTSTRAP -I../../include-spi
TrollVNC_FRAMEWORKS = UIKit Foundation CoreGraphics CoreServices NetworkExtension Security QuartzCore SystemConfiguration
TrollVNC_LDFLAGS = TrollVNC/Preferences.tbd TrollVNC/SpringBoardServices.tbd
TrollVNC_CODESIGN_FLAGS = -STrollVNC/TrollVNC.entitlements
TrollVNC_INSTALL_PATH = /Applications
include $(THEOS_MAKE_PATH)/application.mk
"""
pathlib.Path("app/TrollVNC/Makefile").write_text(makefile, encoding="utf-8")
# The device manager must use its native launcher without any Swift runtime.
manager_makefile = pathlib.Path("Makefile").read_text(encoding="utf-8")
assert "trollvncmanager_FILES += src/TRTask.mm" in manager_makefile, "native manager launcher is missing"
assert "trollvncmanager_FILES += src/TaskProcess+ObjC.swift" not in manager_makefile, "manager still compiles Swift"
assert "trollvncmanager_LDFLAGS += -lswiftFoundation" not in manager_makefile, "obsolete manager Swift link remains"
before_package = pathlib.Path("devkit/before-package.sh").read_text(encoding="utf-8")
assert "ios15_swift_foundation_ordinals.py \"$THEOS_STAGING_DIR" not in before_package, "obsolete manager ordinal patch remains"
print("OK linux_patch.py applied cleanly")
