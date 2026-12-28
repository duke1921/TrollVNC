import pathlib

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

new1 = """    let cocoaError: CocoaError.Code
    if reading {
        switch posixErrno {
        case EFBIG: cocoaError = .fileReadTooLarge
        case ENOENT: cocoaError = .fileReadNoSuchFile
        case EPERM, EACCES: cocoaError = .fileReadNoPermission
        case ENAMETOOLONG: cocoaError = .fileReadUnknown
        default: cocoaError = .fileReadUnknown
        }
    } else {
        switch posixErrno {
        case ENOENT: cocoaError = .fileNoSuchFile
        case EPERM, EACCES: cocoaError = .fileWriteNoPermission
        case ENAMETOOLONG: cocoaError = .fileWriteInvalidFileName
        case EDQUOT, ENOSPC: cocoaError = .fileWriteOutOfSpace
        case EROFS: cocoaError = .fileWriteVolumeReadOnly
        case EEXIST: cocoaError = .fileWriteFileExists
        default: cocoaError = .fileWriteUnknown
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
p.write_text(t.replace(old1, new1, 1).replace(old2, new2, 1), encoding="utf-8")

info = pathlib.Path("app/TrollVNC/Resources")
info.mkdir(parents=True, exist_ok=True)
plist = pathlib.Path("app/TrollVNC/TrollVNC/Info.plist").read_text(encoding="utf-8")
for k, v in {
    "$(PRODUCT_BUNDLE_IDENTIFIER)": "com.82flex.trollvnc",
    "$(EXECUTABLE_NAME)": "TrollVNC",
    "$(PRODUCT_NAME)": "TrollVNC",
    "$(DEVELOPMENT_LANGUAGE)": "en",
    "$(MARKETING_VERSION)": "3.2",
    "$(CURRENT_PROJECT_VERSION)": "272",
}.items():
    plist = plist.replace(k, v)
(info / "Info.plist").write_text(plist, encoding="utf-8")

makefile = """ARCHS := arm64
TARGET := iphone:clang:16.5:15.0
include $(THEOS)/makefiles/common.mk
APPLICATION_NAME = TrollVNC
TrollVNC_FILES = $(wildcard TrollVNC/*.m) TrollVNC/TaskProcess+ObjC.swift
GO_EASY_ON_ME := 1
TrollVNC_CFLAGS = -fobjc-arc -Wno-unused-variable -Wno-unused-but-set-variable -Wno-deprecated-declarations -DTHEBOOTSTRAP=1 -DTHEOS_PACKAGE_SCHEME=\\"bootstrap\\" -DPACKAGE_VERSION=\\"$(PACKAGE_VERSION)\\" -I../../include-spi -ITrollVNC
TrollVNC_SWIFTFLAGS = -DTHEBOOTSTRAP -I../../include-spi
TrollVNC_FRAMEWORKS = UIKit Foundation CoreGraphics CoreServices NetworkExtension Security QuartzCore SystemConfiguration
TrollVNC_LDFLAGS = TrollVNC/Preferences.tbd TrollVNC/SpringBoardServices.tbd
TrollVNC_CODESIGN_FLAGS = -STrollVNC/TrollVNC.entitlements
TrollVNC_INSTALL_PATH = /Applications
include $(THEOS_MAKE_PATH)/application.mk
"""
pathlib.Path("app/TrollVNC/Makefile").write_text(makefile, encoding="utf-8")
print("OK linux_patch.py applied")
