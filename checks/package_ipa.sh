#!/bin/bash
# Build ARM64 iOS device .ipa for Shiqu (unsigned for AltStore/SideStore/Sideloadly by default,
# or signed when DEVELOPMENT_TEAM is provided).
set -euo pipefail
cd "$(dirname "$0")/.."

build_num="${1:-4}"
version="${2:-0.4.0}"
out_dir=".build/ipa"
derived=".build/device-derived"
mkdir -p "$out_dir"

signing_args=(CODE_SIGNING_ALLOWED=NO)
suffix="unsigned"
if [[ -n "${DEVELOPMENT_TEAM:-}" ]]; then
  signing_args=(
    CODE_SIGN_STYLE=Automatic
    DEVELOPMENT_TEAM="$DEVELOPMENT_TEAM"
    -allowProvisioningUpdates
  )
  suffix="signed"
fi

xcodebuild -quiet -project Shiqu.xcodeproj -scheme Shiqu \
  -sdk iphoneos -configuration Release \
  -derivedDataPath "$derived" \
  MARKETING_VERSION="$version" \
  CURRENT_PROJECT_VERSION="$build_num" \
  "${signing_args[@]}" \
  build

app_path="$derived/Build/Products/Release-iphoneos/Shiqu.app"
test -d "$app_path"
bundle_id=$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$app_path/Info.plist")
actual_ver=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$app_path/Info.plist")
actual_build=$(/usr/libexec/PlistBuddy -c "Print :CFBundleVersion" "$app_path/Info.plist")
archs=$(lipo -archs "$app_path/Shiqu")

if [[ "$bundle_id" != "local.shiyue.Shiqu" ]]; then
  echo "Unexpected CFBundleIdentifier: $bundle_id" >&2
  exit 1
fi
if [[ "$archs" != *"arm64"* ]]; then
  echo "Expected arm64 binary, got: $archs" >&2
  exit 1
fi

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/Payload"
cp -R "$app_path" "$stage/Payload/Shiqu.app"
ipa_path="$out_dir/Shiqu-${actual_ver}-b${actual_build}-${suffix}.ipa"
rm -f "$ipa_path"
(cd "$stage" && zip -qry "$OLDPWD/$ipa_path" Payload)

echo "IPA_OK path=$ipa_path bundle=$bundle_id version=$actual_ver build=$actual_build archs=$archs mode=$suffix"
