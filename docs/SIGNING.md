# Retaining the Open Mine update identity

Updates target the APK delivered from commit
`6a65fbbd793b236bb4a94c9f4503ae759df1eead` (package `com.openmine`,
version code `12`). Its public signing certificate SHA-256 is:

`33d6478f76480394a5a67963262d187b89b9a3f8089d631715baab7988f85de2`

The complete public baseline is in `.github/update-identity.json`. The signing
script verifies a recovered keystore against that certificate before Gradle sees
it. APK inspection, emulator artifact checks, and publication verify the same
baseline. Changing the pin or generating another key does not make that new
identity compatible with an installed app. Never uninstall or clear user data
to work around a signature mismatch.

## Restore and retain the delivered key

The original verification run
`47045610915` contains `verification/signing-backup.cms` in its build and
build-reports artifacts. The backup holds the actual PKCS12 keystore and its
password. It is encrypted to both `.github/signing-backup-public.pem` and
`.github/signing-recovery-public.pem`; either matching private recovery key
can decrypt it. Public certificates and the APK cannot recover a private key.

When using OpenSSL CMS recovery, pass the matching public certificate with
`-recip` as well as the private key with `-inkey`, so decryption selects
the correct recipient from the two-recipient envelope.

Keep the encrypted backup durably before its Actions artifact expires. Decrypt
only in private storage, using an existing authorized recovery private key.
Validate the recovered certificate against the pin above. Recovery-key
availability is a separate prerequisite; the repository does not contain one.
Do not generate a replacement signer when recovery is unavailable.

Configure these repository Actions secrets from that exact recovered keystore:

- `OPEN_MINE_SIGNING_P12_BASE64`: base64 encoding of `open-mine.p12`.
- `OPEN_MINE_RETAINED_SIGNING_PASSWORD`: its matching password.

The alias must be `open-mine`. Both secrets are required together. Missing
credentials, bad passwords, malformed keystores, and another signing certificate
stop the build. There is no generated-key fallback.

Source unit tests, lint, and instrumentation compilation run before this signing
gate. Missing credentials still allow those source checks to report their result,
but prevent APK assembly, downloadable APK artifacts, and emulator installation.

For a private local build, the signing preparation script also accepts
`OPEN_MINE_SIGNING_STORE` (absolute path) and `OPEN_MINE_SIGNING_PASSWORD`
as a pair, instead of the CI secrets. Supply a private `RUNNER_TEMP` directory
and `GITHUB_ENV` file for preparation, then load its environment for Gradle.
Do not combine the two input methods. Never place passwords or private keys in
source, shell command arguments, logs, pull requests, or public artifacts.
Direct Gradle assembly without this preparation can use Android's ordinary debug
signer and is not covered by the retained-update guarantee.

Each successful preparation emits another encrypted backup and records
`retained` in `verification/signing-source.txt`. Plaintext working material
stays in a private temporary directory. Failed preparation removes its private
working copy and does not export an identity for Gradle.

## Versions and validation

CI supplies `OPEN_MINE_VERSION_CODE` from the verification workflow's
`github.run_number`. New runs advance it; reruns may keep the same code.
The input must be a decimal integer from `13` through `2100000000`.
Local builds default to `13`; set an explicit code higher than the installed
CI build when producing a local update. A copied workflow with restarted run
numbering must establish a higher version sequence before distributing updates.

The actual APK manifest, signer, source commit, and checksum are recorded in
`verification/apk-evidence.json`. Inspection requires the expected build
version, the retained signer, and a code above the delivered baseline. An APK
with another key is rejected before download artifacts are uploaded. Runtime
jobs recheck the evidence and exact bytes from that build.

The same-signature restart tests exercise data persistence on emulators.
Certificate and version checks establish compatibility with the specified
baseline, not a differently signed installation or an untested physical device.
The original published 0.4.1 certificate remains recorded as historical evidence;
the delivered baseline has a different signer.

Publication copies the already verified APK unchanged. It independently inspects
the actual version and signer and never rebuilds or re-signs it. Release names
and assets include the build version code so subsequent verified updates do not
overwrite an existing release. The verification workflow itself neither
publishes a release nor installs on a personal device.
