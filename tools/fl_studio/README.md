# Open Mine FL Studio composition tools

Coordinated, editable musical sketches for Open Mine's future production agent.
Four Piano Roll scripts generate chords, bass, melody, and a selected drum lane.
A portable Python composer exports the same parts as standard MIDI.

Start with a four-part base (kick, snare, closed hats, bass), then activate or
revise one layer at a time. Approved parts stay fixed in saved session revisions.
The session tools provide the backing for conversational production; natural
language chat and remote DAW control are not connected yet.

**[Latest verified bundles and examples](https://github.com/ether4o4/Open-Mine/actions/workflows/fl-studio.yml?query=is%3Asuccess)**

Open a successful workflow run and download **Open-Mine-FL-Studio** from Artifacts.
The inner `Open-Mine-FL-Studio.zip` contains installable scripts and a portable
composer. `manifest.json` identifies its source commit and file hashes;
`SHA256SUMS.txt` verifies the inner ZIP. Builds and packaging run in GitHub Actions.
Artifacts require GitHub sign-in and expire after 90 days; a newer successful run
replaces the download to use. Source files in `piano_roll/` are packaging inputs.

## Install in FL Studio

1. Extract the Actions artifact, then its inner `Open-Mine-FL-Studio.zip`.
2. Copy the **Open Mine** folder inside **Piano roll scripts** to your FL Studio
   user-data folder: `Documents/Image-Line/FL Studio/Settings/Piano roll scripts/`.
   Use your configured user-data location if it differs. Factory folders are not
   installation targets.
3. In a new 4/4 project, choose an instrument, open its Piano Roll, and open
   **Tools → Scripts → Open Mine**. Select Chords, Bass, Melody, or Drums.
4. Give every part identical **Style, Root, Scale, Bars, BPM, Seed, Density, Swing**.
   Set the project BPM yourself. These scripts create notes; they do not choose
   instruments, change tempo, route the mixer, or arrange the Playlist.
5. Use a common **Start bar** in an empty region to align channels. **Append**
   defaults to the next free bar of each individual channel and can differ between
   channels that already contain music. Preview, then accept or cancel in FL.

Drums generate one lane per channel: kick, snare, closed hi-hat, or open hi-hat.
Choose a sample for that channel. The default note 60 is FL Studio's C5, the normal
sampler root; enable GM pitch only for an instrument with General MIDI mapping.
Existing notes and markers are retained. In the event of an FL host insertion
error, use Cancel/Undo; the script never deletes existing material to recover.

## Portable composer

Python 3.9 or newer is sufficient; the composer needs no third-party dependencies.
From the extracted bundle:

```sh
python composer/cli.py --brief composer/examples/dark_trap.json --output my-beat/revision-001
```

The new output directory contains `composition.mid`, separate part MIDIs,
`composition.json`, and `validation.json`. Existing output directories are refused
to preserve revisions. Import MIDI into FL Studio or BandLab and select sounds.
The examples are generic test material, not inferred from anyone's listening data.

| Setting | Values |
| --- | --- |
| style | `dark_trap`, `warm_lofi`, `melodic` |
| root | Pitch class 0–11: C through B |
| scale | `minor`, `major`, `dorian` |
| bars | 4, 8, 16, 32 in 4/4 |
| bpm | 60–180 |
| seed | 0–2147483647; retain it to reproduce a draft |
| density | 0–1; zero retains the musical skeleton |
| swing | 0–0.3; delays offbeat subdivisions |

Harmony controls bass and melody. Repeated motifs provide continuity, with
restrained variation at phrase boundaries. A seed changes choices inside these
rules; it does not establish originality or artistic merit.

## What is verified

Automated checks cover configuration handling, determinism, scale membership,
pitch ranges, monophony, overlaps, timing, MIDI readability, and the FL script host
contract. Bundled scripts execute against a mock FL API in CI. That check is
separate from executing a script in the installed DAW.

Passing these checks does **not** certify sound design, bass translation, clipping,
mix balance, originality, or whether you enjoy the result. MIDI has no rendered
audio. Sound selection, arrangement, rendering, listening, and feedback remain
part of production. This first toolkit does not yet analyze reference audio,
train a model, control BandLab, or connect the Android agent to a desktop DAW.

## Import a Spotify reference library

```sh
python composer/reference_import.py --input spotify_playlists.zip --output private-project/spotify-profile.json
```

The index records track identities, source CSV rows, playlist membership, duplicate
files, and reference coverage. It handles saved albums separately and excludes
the `Added By` account field. It reads the archive without extracting files or
requesting remote preview URLs. Preview links remain references, not downloaded
audio. Keep the export and derived profile in private project storage.

Playlist membership is not a play count. A large playlist must not overwhelm
smaller reference groups merely because it has more rows. Playlist names and
metadata cannot establish BPM, key, mood, or instrumentation; musical settings
derived from those cues should remain explicit hypotheses until auditioned.

## Build a base, then layers

```sh
python composer/session_cli.py new --brief composer/examples/dark_trap.json --reference-profile private-project/spotify-profile.json --output private-project/revision-001
python composer/session_cli.py add --session private-project/revision-001/session.json --parts melody --reason "Try a melody over the existing base" --output private-project/revision-002
```

Each revision stores the full note plan, active parts, reference-profile hash,
history, validation report, and MIDI for the audible parts. Adding a layer
preserves the base's notes. The initial session deliberately leaves chords,
melody, and open hats inactive. Choose `approve` only after the user accepts the
named active parts; `revise` refuses changes to approved parts. These locks are
workflow consistency checks, not cryptographic access control. Exported MIDI
still needs instruments and rendering before its sound can be judged.

Run `python composer/session_cli.py --help` and a subcommand's `--help` for exact
arguments. The companion [agent workflow](AGENT_GUIDE.md) defines how conversation
should map to a small, inspectable layer change without rerolling approved work.

See [agent workflow](AGENT_GUIDE.md) for the intended integration contract.

## Sources

- [Image-Line Piano Roll scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/pianoroll_scripting_api.htm)
- [Image-Line MIDI scripting](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/midi_scripting.htm)
- FL Studio 2026's installed `Piano roll script reference.txt` and factory examples
  were used to verify the available API names. No factory scripts are redistributed.
- [BandLab supported imports and exports](https://help.bandlab.com/hc/en-us/articles/360036010533-Supported-Import-and-Export-File-Formats)
