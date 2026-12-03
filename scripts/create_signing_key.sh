#!/usr/bin/env bash
# Private signing material is never committed or uploaded unencrypted.
# Import the delivered app's retained identity; never create a replacement key.
set -euo pipefail
umask 077
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo_dir=$(dirname -- "$script_dir")
: "${RUNNER_TEMP:?A private build temporary directory is required}"
: "${GITHUB_ENV:?A private build environment file is required}"
secret_input=0
local_input=0
if [ -n "${OPEN_MINE_SIGNING_P12_BASE64:-}" ] || [ -n "${OPEN_MINE_RETAINED_SIGNING_PASSWORD:-}" ]; then
  secret_input=1
fi
if [ -n "${OPEN_MINE_SIGNING_STORE:-}" ] || [ -n "${OPEN_MINE_SIGNING_PASSWORD:-}" ]; then
  local_input=1
fi
if [ "$secret_input" = 1 ] && [ "$local_input" = 1 ]; then
  printf '%s\n' 'Provide either retained CI signing secrets or a local retained keystore, not both.' >&2
  exit 1
fi
if [ "$secret_input" = 1 ]; then
  : "${OPEN_MINE_SIGNING_P12_BASE64:?Both retained signing secrets are required}"
  : "${OPEN_MINE_RETAINED_SIGNING_PASSWORD:?Both retained signing secrets are required}"
  signing_password="$OPEN_MINE_RETAINED_SIGNING_PASSWORD"
elif [ "$local_input" = 1 ]; then
  : "${OPEN_MINE_SIGNING_STORE:?Both local signing environment values are required}"
  : "${OPEN_MINE_SIGNING_PASSWORD:?Both local signing environment values are required}"
  test -f "$OPEN_MINE_SIGNING_STORE"
  signing_password="$OPEN_MINE_SIGNING_PASSWORD"
else
  printf '%s\n' 'The retained signing identity is required. Recover the delivered APK key and configure signing before building an update. No replacement key will be generated.' >&2
  exit 1
fi
if [[ "$signing_password" == *$'\n'* ]] || [[ "$signing_password" == *$'\r'* ]]; then
  printf '%s\n' 'Retained signing passwords must fit on one environment-file line.' >&2
  exit 1
fi
signing_dir=$(mktemp -d "${RUNNER_TEMP}/open-mine-signing.XXXXXX")
signing_prepared=0
trap 'if [ "$signing_prepared" != 1 ]; then rm -rf -- "$signing_dir"; fi' EXIT
if [ "$secret_input" = 1 ]; then
  printf '%s' "$OPEN_MINE_SIGNING_P12_BASE64" | base64 --decode > "$signing_dir/open-mine.p12"
else
  cp -- "$OPEN_MINE_SIGNING_STORE" "$signing_dir/open-mine.p12"
fi
export OPEN_MINE_SIGNING_PASSWORD="$signing_password"
if ! keytool -list -keystore "$signing_dir/open-mine.p12" -storetype PKCS12 \
  -storepass:env OPEN_MINE_SIGNING_PASSWORD -alias open-mine >/dev/null 2>&1; then
  printf '%s\n' 'Cannot open the retained signing key with alias open-mine. Check its credentials; no replacement key will be generated.' >&2
  exit 1
fi
keytool -exportcert -keystore "$signing_dir/open-mine.p12" -storetype PKCS12 \
  -storepass:env OPEN_MINE_SIGNING_PASSWORD -alias open-mine -file "$signing_dir/signer.der" >/dev/null 2>&1
python3 "$script_dir/update_identity.py" --certificate "$signing_dir/signer.der"
# All validation above must finish before exposing this identity to Gradle.
printf '%s' "$signing_password" > "$signing_dir/password.txt"
cd "$repo_dir"
mkdir -p verification
tar -C "$signing_dir" -czf "$signing_dir/signing-backup.tar.gz" open-mine.p12 password.txt
openssl cms -encrypt -binary -aes-256-cbc -in "$signing_dir/signing-backup.tar.gz" \
  -outform DER -out verification/signing-backup.cms \
  .github/signing-backup-public.pem .github/signing-recovery-public.pem
rm "$signing_dir/signing-backup.tar.gz"
printf '%s\n' retained > verification/signing-source.txt
printf 'OPEN_MINE_SIGNING_STORE=%s\nOPEN_MINE_SIGNING_PASSWORD=%s\n' \
  "$signing_dir/open-mine.p12" "$signing_password" >> "$GITHUB_ENV"
signing_prepared=1
