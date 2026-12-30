# backlater

`later` is a small command line tool that reminds you of things in the
terminal, and tells you when a long command is done.

Set a reminder:

```
$ later "check deploy" in 20m
(After 20 minutes)
[1] check deploy (due now)
```

Or run a long command in the background, so your terminal stays free:

```
$ later run ./backup.sh
(When it exits)
[2] ./backup.sh finished in 4m12s, log: ~/.later/logs/2.log
(command output)
```

The lines after the parentheses are what you see when the time is up or the
command ends.

If you closed that terminal, the note shows up in the next one you use.

There is no daemon. Each reminder or command has its own small background
process, which exits when it's done.

## Installation

You need Python 3.9 or later, on Linux or macOS.

With [pipx](https://pipx.pypa.io):

```
pipx install git+https://github.com/filippo-12/backlater
```

Or clone the repository and link it from a folder in your `PATH`:

```
git clone https://github.com/filippo-12/backlater
ln -s "$PWD/backlater/later" ~/.local/bin/later
```

### Desktop notifications (optional)

`later` can also send a desktop notification when a note is due. On macOS this
works out of the box. On Linux it needs `notify-send`, which many desktops
already have. If yours doesn't, install it:

```
sudo apt install libnotify-bin        # Debian, Ubuntu, Mint
sudo dnf install libnotify            # Fedora
sudo pacman -S libnotify              # Arch
sudo zypper install libnotify-tools   # openSUSE
```

## Commands

```
later "check deploy" in 20m   create a reminder
later run ./backup.sh         run a command in the background
later list                    show what is waiting or running
later expired                 show past notes and finished commands
later status                  show everything, and how many logs there are
later snooze 3 10m            show reminder 3 again in 10 minutes
later delete 3                delete a reminder or stop a command
later delete --all            delete everything waiting or running
later clean                   remove expired notes and their logs
later uninstall               delete all data and remove later
later help                    show a short help
```

### Reminders

Durations look like `30s`, `20m`, `2h`, `1d` or `1h30m`. You can leave out the
`in`:

```
later "check deploy" 20m
```

Use `later list` to see what is coming up:

```
ID  TYPE      STATUS   WHEN       WHAT
3   reminder  waiting  in 12m     check deploy
4   run       running  for 4m12s  ./backup.sh
```

Notes that are due but haven't been shown yet are listed here too. IDs are
reused once they are free.

### Running commands

Write the command as you normally would, options included:

```
later run rsync -a --delete photos/ /mnt/backup/
```

If it contains `&&`, `|`, `;` or `>`, put it in quotes:

```
later run 'make && make test'
```

Without the quotes, your shell would run only `make` in the background and
start `make test` right away.

A quoted command is run by `sh`, so a path with spaces needs quotes of its own:

```
later run "'./my script.sh'"
```

When the command ends, its output is printed below the note. If it's long you
get the last 40 lines, and the rest is in the log.

Shell aliases and functions don't work here. Deleting a running command also
stops the processes it started.

### After a reboot

Reminders are picked up again the next time you use `later`, or when you open a
terminal if you have the hook described below. Commands are not restarted. They
are marked as interrupted.

## Shell hook (optional)

Normally a note is printed as soon as it's due, even if you are typing. With the
hook it waits for the next prompt instead. The downside is that if you leave the
terminal alone, you won't see anything until you press Enter.

To enable it, add this at the end of `~/.bashrc`:

```
command -v later >/dev/null && eval "$(later hook bash)"
```

or, if you use zsh, at the end of `~/.zshrc`:

```
command -v later >/dev/null && eval "$(later hook zsh)"
```

Then open a new terminal, or reload the file with `source ~/.bashrc` or
`source ~/.zshrc`.

If `later` isn't in your `PATH`, use its full path in both places. When you
create a reminder without the hook, `later` prints the right line for you. If
the line is there but the terminal hasn't loaded it yet, it tells you to reload.

The hook also turns on completion: press Tab after `later` to complete commands,
after `later delete` or `later snooze` to complete IDs, and after `later run` to
complete file names. In zsh it needs `compinit`, called before the hook line. If
completion doesn't work there, put this above it:

```
autoload -Uz compinit && compinit
```

To disable it, remove the line and open a new terminal.

## Where data is kept

Everything is in `~/.later`, readable only by you:

- `later.json` has the reminders and commands
- `logs/` has the output of the commands
- `lock` and `index` are small files used internally

To use another folder, set `LATER_DIR`.

A week after you have seen a note, it is removed together with its log. If you
don't want to wait, use `later clean`.

## Warnings

- Without the hook, notes can appear in the middle of a line you are typing.
  What you typed is not lost.
- With the hook, notes appear at the next prompt. Only desktop notifications are
  immediate.
- Commands run with your user's permissions.
- Commands that ask for input or a password don't work with `later run`.
- Reminders and logs are saved as plain text, and may contain sensitive data.
- Logs have no size limit.
- Don't rely on it for critical reminders.
- It comes as is, with no warranty. Use it at your own risk.

## Updating

With pipx:

```
pipx reinstall backlater
```

If you cloned the repository, run `git pull` inside it.

## Uninstalling

```
later uninstall
```

After asking for confirmation, this stops anything that is still running and
deletes all reminders and logs. If you installed it with pipx, it then removes
the package too.

If you cloned the repository, it tells you what to delete: the clone and the
link. The hook line, if you added it, is also left for you to remove.

## License

MIT, see [LICENSE](LICENSE).
