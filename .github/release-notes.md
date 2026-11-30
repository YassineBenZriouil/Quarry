## Download

| Your computer | Download |
| --- | --- |
| Mac with Apple silicon (M1, M2, M3, M4 and later) | [Quarry-mac-AppleSilicon.dmg](https://github.com/{{REPO}}/releases/download/{{TAG}}/Quarry-mac-AppleSilicon.dmg) |
| Mac with an Intel processor | [Quarry-mac-Intel.dmg](https://github.com/{{REPO}}/releases/download/{{TAG}}/Quarry-mac-Intel.dmg) |
| Windows 10 or 11 (64-bit) | [Quarry-Windows-Setup.exe](https://github.com/{{REPO}}/releases/download/{{TAG}}/Quarry-Windows-Setup.exe) |

Not sure which Mac you have? Open the Apple menu → **About This Mac** and look at "Chip"
or "Processor". Quarry needs macOS 14 (Sonoma) or later.

Everything Quarry needs, including the Tesseract OCR engine, is inside the download.
There is nothing else to install.

### Mac: install and first launch

1. Open the downloaded `.dmg` and drag **Quarry** onto the **Applications** folder.
2. Open Quarry from Applications (or Launchpad).
3. The first time, macOS may say it can't verify the developer, because Quarry isn't
   signed with a paid Apple certificate yet. To open it anyway:
   - **macOS 15 Sequoia or later:** click **Done**, then open **System Settings →
     Privacy & Security**, scroll down and click **Open Anyway** next to the Quarry
     message, and confirm with your password.
   - **macOS 14 Sonoma:** right-click (or Control-click) Quarry in Applications, choose
     **Open**, then click **Open** again.

   You only need to do this once.

### Windows: install and first launch

1. Run `Quarry-Windows-Setup.exe`.
2. If Windows shows "Windows protected your PC" (SmartScreen), click **More info** →
   **Run anyway**. This appears because the installer isn't code-signed yet.
3. Follow the installer. Quarry is then in the Start menu.
