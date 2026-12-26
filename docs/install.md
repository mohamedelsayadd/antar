# Install

Open a terminal once and paste one line.

=== "macOS and Linux"

    ```sh
    curl -LsSf https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.sh | sh
    ```

=== "Windows"

    ```powershell
    powershell -ExecutionPolicy ByPass -c "(iwr -useb https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.ps1).Content | iex"
    ```

It installs [uv](https://docs.astral.sh/uv/) if you do not have it, Antar, a Chromium browser and an **Antar icon**, and then opens Antar. You can read the scripts first: [install.sh](https://github.com/mohamedelsayadd/antar/blob/main/install.sh), [install.ps1](https://github.com/mohamedelsayadd/antar/blob/main/install.ps1). They need no administrator rights. Only on Linux, if system libraries for Chromium are missing, you are asked before your password is used to install them.

From then on, click the icon. Antar opens in its own window if you have Chrome, Edge or Chromium, and otherwise in a tab of your browser. The page guides you through the setup and ends with a **Start** button. Prefer the terminal? Use `antar setup`; both share the same settings.

- You sign in to your AI first. Then you add your CV, and Antar fills your profile from it. You check the values before they are saved.
- **Quick Setup** asks only what is needed.
- **Full Setup** also asks for salaries, excluded countries, queries, model, limits and hours.

**Updates:** the page tells you about a new version and installs it when you press **Update**. You can also run the install line again. Your settings and data stay. If you installed Antar with `uv tool install`, run the line once to get the icon.

Everything can be changed later under Settings on the page, or with `antar setup`, where Enter keeps the current value.

## Uninstall

```sh
antar uninstall
```

It turns the schedule off and removes the icon, the browser and Antar. It asks whether to delete your data in `~/.antar` too; the default is No. `uv` stays, because other programs may use it.
