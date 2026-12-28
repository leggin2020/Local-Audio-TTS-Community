![Local Audio TTS: type, listen and clone your voice on your PC](docs/images/cover-en.png)

[Español](README.md) · **English**

# Local Audio TTS

Turn text into speech and clone voices on your own Windows PC, with no internet, no GPU and no subscriptions. It comes with
22 voices in 9 languages and an interface in English and Spanish.

The web app, the installer and the code are the work of **[OLLERDev](https://ollerdev.com)**, open sourced for the
community. The speech is made by [NeuTTS Mini 1](https://huggingface.co/neuphonic/neutts-mini-1), a model by Neuphonic.

## What you can do

- **Read text aloud** in English, Spanish, French, German, Italian, Portuguese, Japanese, Korean and Chinese. Audio starts
  in less than a tenth of a second, and each word lights up as it is read.
- **Give it emotion.** Pick a mood (happy, excited, tender, calm, sad, angry, surprised or whisper) for the whole text or for
  one sentence, and add pauses, sighs and laughs wherever you like.
- **Clone a voice** from 5 to 8 seconds of speech, with the microphone or a WAV or MP3 file. Cloned voices are saved on your
  PC.
- **Work with long text**, up to 5,000 characters, which is about 6 minutes of audio.
- **Download** the result as WAV or MP3.
- **Update with one click.** The app tells you when there is a new version and updates itself, with nothing to reinstall.

![The app reading a text in English](docs/images/app-en.png)

## Requirements

| | |
|---|---|
| System | 64-bit Windows 10 or 11 |
| Memory | 16 GB of RAM. The app uses 0.3 to 0.5 GB |
| Processor | Intel or AMD with AVX2 (most since 2013 for Intel and 2015 for AMD). No graphics card needed |
| Disk | 1.5 GB free during installation; it takes up about 450 MB |
| Internet | To install and to look for updates. Everything else works offline |
| Account | A free [Hugging Face](https://huggingface.co/join) account, which the model's author asks for |

You don't need to install Python or anything else first, or have administrator rights.

## Installation

1. **Download the project.** Open [the repository](https://github.com/leggin2020/Local-Audio-TTS-Community), press
   **Code** and then **Download ZIP**.
2. **Extract the ZIP.** Right-click the file and choose **Extract All**. Use a permanent folder, such as `C:\LocalAudioTTS`
   or Documents, because the app stays there.
3. **Open `Install.bat`** with a double click. If Windows shows "Windows protected your PC", press **More info** and **Run
   anyway**: it appears because the installer is not signed, and you can read all of its code in the `installer` folder.
4. **Press Install.** The installer checks your computer, downloads only what is missing (about 350 MB), tests everything and
   opens the app in your browser.

![The installer with every check passed](docs/images/installer-en.png)

### The only part you do yourself

The voice model is free, but Neuphonic asks you to accept its licence. The installer opens the pages and guides you:

1. **Authorize the download.** Sign in to Hugging Face, or create the account, and type the code the installer shows. Hugging
   Face lists broad permissions because this is the login of its official tool. The installer uses it only to download the
   model and does not save it on your PC. You can revoke it afterwards in your account settings.
2. **Accept the model's terms.** Fill in the two fields and press **Agree and access repository**. Approval is immediate and
   the installation continues by itself.

### What the installer checks

| Group | Checks |
|---|---|
| This computer | 64-bit Windows, a processor with AVX2, memory, disk space and write access to the folder |
| Installation | Its own Python 3.12, 21 components with pinned versions and checksums, access to the model, and model files verified against the author's checksums |
| Tests | All 22 voices in the 9 languages, a complete voice clone, and the web app from end to end |
| Ready to use | A desktop shortcut |

If something fails, that item turns red and says why. Press **Try again**: what is already installed is not repeated. You can
also open `Install.bat` later to repair the installation.

## Everyday use

Open the **Local Audio TTS** shortcut on the desktop, or `Start Local Audio TTS.bat`. The app opens at
<http://127.0.0.1:7869>. Keep the black window open while you use it and close it to stop.

### Emotion, pauses and laughs

- **Mood.** Press one under the text and it applies to all of it. Select a sentence first and it applies only to that.
- **Insert.** The **Pause**, **Sigh** and **Laugh** buttons put a tag where the cursor is.
- **Typing it.** You can also type the tags, in English or Spanish:

  ```text
  [surprised] We won? [happy] I can't believe it! [pause 1s] [tender] Thank you for everything. [sigh] [/tender]
  ```

  A mood lasts until the next one, or until you close it, as in `[happy]Hello![/happy]`.
- **Advanced.** The strength of the mood, shorter or longer pauses, and soft breaths between sentences.

The first time you use a voice in a mood, the app takes about 3 seconds to prepare it; after that it is instant. It works with
your cloned voices too. Moods change the melody, pace and brightness of the voice: they bring a reading to life, but they don't
replace an actor. Sighs and breaths are sounds the app adds. **Original** leaves the voice as the model makes it.

### Clone a voice

![The three steps to clone a voice](docs/images/clone-en.png)

1. Choose **Voice cloning** and the language of the recording.
2. Read the suggested sentence aloud, or upload a clip and type exactly what is said in it.
3. Give it a name and save it. It sounds best in the language of the recording, though it can speak all nine.

Only clone your own voice, or one you have permission to use.

### Update

![The notice of a new version, with the Update now button](docs/images/update-en.png)

When there is a new version in this repository, the app tells you when it opens, or within hours if it is already open. Press
**Update now** and it does the rest:

1. It downloads the new version while you keep working. If a component changed, it fetches only that one.
2. It tests it on your PC. If something fails, it tells you and you stay on the version you had.
3. It restarts and the page comes back by itself, with the text you were writing.

It usually takes less than a minute. Your cloned voices, your settings and the model are not touched; the session's list of
audio is cleared, so download anything you want to keep first. If a version brings a new voice model, the installer opens to
download it.

The version you have is at the bottom of the page. Press it to look for updates right then, or to turn off the automatic
check.

**No version at the bottom of your page?** Your copy is older than this feature. Update it by hand just once: close the app,
download the ZIP and copy its contents over your folder, replacing the files. Your voices and the model stay, and from then on
it updates with the button.

## Performance

Measured on a 4-core Intel Core i5-1035G1 with 16 GB of RAM and no graphics card:

| | |
|---|---|
| First sound | 0.04 to 0.08 seconds |
| Speed | 8 to 12 times faster than real time; 6 to 11 in Japanese, Korean and Chinese |
| Memory | About 320 MB in everyday use, up to 480 MB after using many voices and moods |

It uses 4 processor threads. To leave more room for other programs, run `"Start Local Audio TTS.bat" --threads 2`, which keeps
about 90% of the speed.

## Troubleshooting

| Problem | Solution |
|---|---|
| The installer asks you to extract the ZIP | You opened it from inside the ZIP. Extract everything first |
| No connection to github.com, pypi.org or huggingface.co | Check your internet. On a company network, ask for those sites to be allowed |
| You moved the folder and it no longer opens | Open `Install.bat` and press Install: it repairs the environment |
| "Port 7869 is in use" | Another program uses that port. Run `"Start Local Audio TTS.bat" --port 7870` |
| The microphone doesn't record | Allow the microphone in the browser and in Windows Settings, Privacy & security, Microphone |
| An update does not finish | The notice says why, and the details are in `.update\update.log`. If the app no longer opens, download the ZIP and copy its contents over your folder: you keep your voices and the model |
| You changed one of the app's files | The update replaces it, but keeps yours in `.update\previous` until the next one |
| The cloned voice sounds wrong | Record somewhere quiet, for 5 to 8 seconds, and check that the text matches word for word |
| The installer's window doesn't appear | In a terminal, run `Install.bat --console` to see it as text. Details are kept in `.tools\install.log` |

**Another PC without a Hugging Face account:** copy the `models` folder too, and the installer won't ask for the account.

**Uninstall:** delete the folder and the shortcut. Nothing else is left on the system.

## Privacy

Your text, recordings and audio never leave your PC. The server answers only your own computer and refuses requests from
other pages. NeuTTS's usage reports are turned off. Cloned voices are kept in `data\voices` until you delete them, without the
original recording, and generated audio is kept in memory only.

The only connection the app makes is to GitHub, to ask which version is the latest and to download it when you say so. It
sends nothing of yours; as with any website you visit, GitHub sees your IP address. You can turn off the automatic check by
pressing the version at the bottom of the page.

## Contributing

This project belongs to the community and all help is welcome: ideas, bug reports, translations, documentation and code.

1. To suggest something or report a bug, open an
   [issue](https://github.com/leggin2020/Local-Audio-TTS-Community/issues).
2. To contribute code, fork the repository, create a branch and send a pull request that explains what changes and why.
3. Give your commits a title anyone can understand: it appears under **What's new** when the app announces the version.
4. Run the tests before you send it. The first two need nothing else, the third uses the running app and the fourth needs git:

```powershell
.venv\Scripts\python.exe tests\test_text.py
.venv\Scripts\python.exe tests\test_expression.py
.venv\Scripts\python.exe tests\test_api.py
.venv\Scripts\python.exe tests\test_update.py
```

Everything that lands on this repository's `main` branch is offered as an update to the people who use the app.

| Folder | Contents |
|---|---|
| `app\` | Server (Python standard library), speech engine, emotion (`expression.py`), text and updates |
| `app\web\` | Interface in HTML, CSS and JavaScript, with no dependencies |
| `installer\` | Installer: window, steps and texts in both languages |
| `tests\` | Tests, benchmarks and a mock server for working without the model |

## Credits and licences

**Local Audio TTS** is a project by **OLLERDev**: [ollerdev.com](https://ollerdev.com) ·
[softprimeplus@gmail.com](mailto:softprimeplus@gmail.com)

- **The web app, the installer and all other code in this repository** are under the [MIT licence](LICENSE): use, change and
  share them, as long as you keep OLLERDev's notice.
- **The NeuTTS Mini 1 model and its engine** belong to [Neuphonic](https://neuphonic.com) and are not included in this
  repository; the installer downloads them. The model is under the
  [NeuTTS Open License 1.1](https://github.com/neuphonic/neutts/blob/main/LICENSE): free for research and non-commercial use,
  and for commercial use by entities with annual revenue under US$1 million. That condition also covers the audio
  you generate. Read it before using it in your organisation.
- **The built-in voices** come from FLEURS (CC BY 4.0) and Common Voice (CC0), as listed in
  [Neuphonic's attributions](https://github.com/neuphonic/neutts/blob/main/neutts/voices/VOICES.md).
- The idea for the interface was inspired by [neutts-gui](https://github.com/amrrs/neutts-gui), for Mac. This project was
  written from scratch for Windows.

Local Audio TTS is independent and is not affiliated with Neuphonic or Hugging Face.
