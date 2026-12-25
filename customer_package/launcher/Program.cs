using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal static class Program
{
    private const string DashboardUrl = "https://aegis.localhost";
    private const string ReleasesUrl = "https://github.com/Mahanteshmcb/Aegis/releases";

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length == 1 && string.Equals(args[0], "--help", StringComparison.OrdinalIgnoreCase))
        {
            MessageBox.Show(
                "Aegis workstation manager\n\nOpen the app with no arguments for install, update, backup, restore, administrator recovery, start, and stop controls.\nUse --start or --stop to run a service action directly.",
                "Aegis",
                MessageBoxButtons.OK,
                MessageBoxIcon.Information);
            return 0;
        }
        if (args.Length == 1 && (string.Equals(args[0], "--start", StringComparison.OrdinalIgnoreCase) ||
            string.Equals(args[0], "--stop", StringComparison.OrdinalIgnoreCase)))
        {
            string script = string.Equals(args[0], "--stop", StringComparison.OrdinalIgnoreCase)
                ? "stop.ps1"
                : "start.ps1";
            return RunDirectScript(script);
        }
        if (args.Length != 0)
        {
            MessageBox.Show("Unknown command-line option. Use --help for usage.", "Aegis", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 2;
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new ManagerForm());
        return 0;
    }

    private static int RunDirectScript(string scriptName)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string scriptPath = Path.Combine(root, scriptName);
        string powershell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        if (!File.Exists(scriptPath) || !File.Exists(powershell))
        {
            MessageBox.Show("Could not find the Aegis script or Windows PowerShell 5.1.", "Aegis", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        var startInfo = new ProcessStartInfo
        {
            FileName = powershell,
            Arguments = "-NoLogo -NoProfile -ExecutionPolicy Bypass -File \"" + scriptPath + "\"",
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = false
        };
        using (Process process = Process.Start(startInfo))
        {
            if (process == null)
            {
                return 1;
            }
            process.WaitForExit();
            return process.ExitCode;
        }
    }

    private sealed class ManagerForm : Form
    {
        private readonly string _root = AppDomain.CurrentDomain.BaseDirectory;
        private readonly TextBox _email = new TextBox();
        private readonly Panel _emailPanel = new Panel();
        private readonly Label _status = new Label();
        private readonly ProgressBar _progress = new ProgressBar();
        private readonly RichTextBox _activity = new RichTextBox();
        private readonly Button _installButton = new Button();
        private readonly Button _startButton = new Button();
        private readonly Button _stopButton = new Button();
        private readonly Button _backupButton = new Button();
        private readonly Button _restoreButton = new Button();
        private readonly Button _recoverButton = new Button();
        private readonly Button _dashboardButton = new Button();
        private readonly Button _releasesButton = new Button();
        private readonly Button _trustButton = new Button();
        private readonly Button _removeTrustButton = new Button();
        private bool _installed;
        private bool _busy;

        internal ManagerForm()
        {
            Text = "Aegis Workstation";
            StartPosition = FormStartPosition.CenterScreen;
            MinimumSize = new Size(760, 570);
            Size = new Size(920, 700);
            BackColor = Color.FromArgb(246, 248, 251);
            Font = new Font("Segoe UI", 9F);

            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 6,
                Padding = new Padding(22),
                BackColor = BackColor
            };
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 72));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 58));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 108));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 56));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 64));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            Controls.Add(layout);

            var header = new Panel { Dock = DockStyle.Fill };
            var title = new Label
            {
                Text = "Aegis Workstation",
                Font = new Font("Segoe UI Semibold", 21F, FontStyle.Bold),
                ForeColor = Color.FromArgb(28, 45, 68),
                AutoSize = true,
                Location = new Point(0, 0)
            };
            var subtitle = new Label
            {
                Text = "Local simulation environment | Docker Desktop required",
                ForeColor = Color.FromArgb(91, 105, 122),
                AutoSize = true,
                Location = new Point(2, 42)
            };
            header.Controls.Add(title);
            header.Controls.Add(subtitle);
            layout.Controls.Add(header, 0, 0);

            _emailPanel.Dock = DockStyle.Fill;
            var emailLabel = new Label
            {
                Text = "Initial administrator email",
                AutoSize = true,
                Location = new Point(0, 7),
                ForeColor = Color.FromArgb(44, 58, 76)
            };
            _email.Location = new Point(190, 3);
            _email.Width = 320;
            _email.Anchor = AnchorStyles.Left | AnchorStyles.Top | AnchorStyles.Right;
            _emailPanel.Controls.Add(emailLabel);
            _emailPanel.Controls.Add(_email);
            layout.Controls.Add(_emailPanel, 0, 1);

            var actions = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.LeftToRight,
                WrapContents = true,
                Padding = new Padding(0, 4, 0, 0)
            };
            ConfigureButton(_installButton, "Install / Update", Color.FromArgb(25, 102, 170));
            ConfigureButton(_startButton, "Start", Color.FromArgb(50, 123, 93));
            ConfigureButton(_stopButton, "Stop", Color.FromArgb(103, 115, 130));
            ConfigureButton(_backupButton, "Back up data", Color.FromArgb(83, 91, 157));
            ConfigureButton(_restoreButton, "Restore backup", Color.FromArgb(112, 83, 129));
            ConfigureButton(_recoverButton, "Recover admin", Color.FromArgb(145, 91, 74));
            ConfigureButton(_dashboardButton, "Open dashboard", Color.FromArgb(42, 117, 154));
            ConfigureButton(_releasesButton, "Get another version", Color.FromArgb(88, 100, 117));
            _installButton.Click += delegate { InstallOrUpdate(); };
            _startButton.Click += delegate { RunScripts(new[] { "start.ps1" }, String.Empty, true); };
            _stopButton.Click += delegate { RunScripts(new[] { "stop.ps1" }, String.Empty, false); };
            _backupButton.Click += delegate { CreateBackup(); };
            _restoreButton.Click += delegate { RestoreBackup(); };
            _recoverButton.Click += delegate { RecoverAdminPassword(); };
            _dashboardButton.Click += delegate { OpenUrl(DashboardUrl); };
            _releasesButton.Click += delegate { OpenUrl(ReleasesUrl); };
            actions.Controls.AddRange(new Control[]
            {
                _installButton, _startButton, _stopButton, _backupButton, _restoreButton, _recoverButton, _dashboardButton, _releasesButton
            });
            layout.Controls.Add(actions, 0, 2);

            var trustPanel = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.LeftToRight,
                WrapContents = false,
                Padding = new Padding(0, 5, 0, 0)
            };
            var trustLabel = new Label
            {
                Text = "HTTPS trust (this Windows user only):",
                AutoSize = true,
                Margin = new Padding(0, 11, 9, 0),
                ForeColor = Color.FromArgb(44, 58, 76)
            };
            ConfigureButton(_trustButton, "Trust this device", Color.FromArgb(57, 113, 137));
            ConfigureButton(_removeTrustButton, "Remove HTTPS trust", Color.FromArgb(119, 81, 81));
            _trustButton.Width = 160;
            _removeTrustButton.Width = 170;
            _trustButton.Height = 36;
            _removeTrustButton.Height = 36;
            _trustButton.Margin = new Padding(0, 0, 8, 0);
            _removeTrustButton.Margin = new Padding(0, 0, 8, 0);
            _trustButton.Click += delegate { TrustLocalCertificate(); };
            _removeTrustButton.Click += delegate { RemoveLocalCertificateTrust(); };
            trustPanel.Controls.Add(trustLabel);
            trustPanel.Controls.Add(_trustButton);
            trustPanel.Controls.Add(_removeTrustButton);
            layout.Controls.Add(trustPanel, 0, 3);

            var progressPanel = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 2,
                Padding = new Padding(0, 0, 0, 5)
            };
            progressPanel.RowStyles.Add(new RowStyle(SizeType.Absolute, 25));
            progressPanel.RowStyles.Add(new RowStyle(SizeType.Absolute, 22));
            _status.Dock = DockStyle.Fill;
            _status.TextAlign = ContentAlignment.MiddleLeft;
            _progress.Dock = DockStyle.Fill;
            _progress.Minimum = 0;
            _progress.Maximum = 100;
            progressPanel.Controls.Add(_status, 0, 0);
            progressPanel.Controls.Add(_progress, 0, 1);
            layout.Controls.Add(progressPanel, 0, 4);

            var activityPanel = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 2
            };
            activityPanel.RowStyles.Add(new RowStyle(SizeType.Absolute, 25));
            activityPanel.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            var activityTitle = new Label
            {
                Text = "Setup and maintenance activity",
                Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleLeft,
                ForeColor = Color.FromArgb(44, 58, 76)
            };
            _activity.Dock = DockStyle.Fill;
            _activity.ReadOnly = true;
            _activity.WordWrap = false;
            _activity.BackColor = Color.FromArgb(24, 31, 42);
            _activity.ForeColor = Color.FromArgb(225, 233, 243);
            _activity.Font = new Font("Consolas", 9F);
            activityPanel.Controls.Add(activityTitle, 0, 0);
            activityPanel.Controls.Add(_activity, 0, 1);
            layout.Controls.Add(activityPanel, 0, 5);

            _installed = File.Exists(Path.Combine(_root, ".env.customer"));
            RefreshState();
            AppendOutput("The progress bar shows setup stages. Docker build output below identifies the image steps being processed.");
            AppendOutput("Use Recover admin to change an administrator password only when it still matches the development default.");
            AppendOutput("To use another release, download it, close this manager, extract it over this folder while preserving .env.customer and customer-data, then reopen Aegis.exe.");
            FormClosing += OnFormClosing;
        }

        private static void ConfigureButton(Button button, string text, Color color)
        {
            button.Text = text;
            button.Width = 142;
            button.Height = 42;
            button.Margin = new Padding(0, 0, 9, 8);
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 0;
            button.BackColor = color;
            button.ForeColor = Color.White;
            button.Cursor = Cursors.Hand;
        }

        private void RefreshState()
        {
            string envFile = Path.Combine(_root, ".env.customer");
            bool configured = File.Exists(envFile);
            bool setupPending = configured && HasPendingBootstrap(envFile);
            _installed = configured && !setupPending;
            _emailPanel.Visible = !configured;
            _startButton.Enabled = _installed && !_busy;
            _stopButton.Enabled = _installed && !_busy;
            _backupButton.Enabled = _installed && !_busy;
            _restoreButton.Enabled = _installed && !_busy;
            _recoverButton.Enabled = _installed && !_busy;
            _dashboardButton.Enabled = _installed && !_busy;
            _releasesButton.Enabled = !_busy;
            bool hasLocalCa = File.Exists(Path.Combine(_root, "customer-data", "tls", "ca.crt"));
            _trustButton.Enabled = hasLocalCa && !_busy;
            _removeTrustButton.Enabled = hasLocalCa && !_busy;
            _installButton.Enabled = !_busy;
            _status.ForeColor = _installed ? Color.FromArgb(43, 111, 82) : Color.FromArgb(125, 83, 26);
            _status.Text = _installed
                ? "Installed | Existing database and customer files are retained"
                : configured
                    ? "Setup incomplete | Choose Install / Update to continue with saved credentials"
                    : "Not installed | Enter an email to begin first-time setup";
        }

        private static bool HasPendingBootstrap(string envFile)
        {
            foreach (string line in File.ReadAllLines(envFile))
            {
                if (Regex.IsMatch(line, "^AEGIS_BOOTSTRAP_ADMIN_(EMAIL|PASSWORD)=.+$"))
                {
                    return true;
                }
            }
            return false;
        }

        private void InstallOrUpdate()
        {
            if (File.Exists(Path.Combine(_root, ".env.customer")))
            {
                string message = _installed
                    ? "An encrypted full-database backup will be created before the update and retained with the three latest backups. Continue?"
                    : "The previous first-time setup did not finish. Continue using the saved setup credentials?";
                DialogResult result = MessageBox.Show(
                    message,
                    _installed ? "Back up and update Aegis" : "Continue Aegis setup",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning);
                if (result != DialogResult.Yes)
                {
                    return;
                }
                string backupName;
                string backupPassword;
                if (!PromptForBackupCredentials("Back up and update Aegis", true, out backupName, out backupPassword))
                {
                    return;
                }
                RunScripts(
                    new[] { "update.ps1" },
                    "-BackupName \"" + backupName + "\"",
                    true,
                    backupPassword);
                backupPassword = null;
                return;
            }

            string email = _email.Text.Trim();
            if (!Regex.IsMatch(email, @"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"))
            {
                MessageBox.Show("Enter a valid administrator email address.", "Aegis", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                _email.Focus();
                return;
            }
            RunScripts(new[] { "install.ps1" }, "-AdminEmail \"" + email + "\"", true);
        }

        private void CreateBackup()
        {
            DialogResult result = MessageBox.Show(
                "This creates an encrypted, full-database backup. It includes all accounts and password hashes. The encryption password is never saved; keep it separately because it cannot be recovered. Only the three latest backups are retained.",
                "Back up Aegis data",
                MessageBoxButtons.OKCancel,
                MessageBoxIcon.Information);
            if (result == DialogResult.OK)
            {
                string backupName;
                string backupPassword;
                if (!PromptForBackupCredentials("Create encrypted backup", true, out backupName, out backupPassword))
                {
                    return;
                }
                RunScripts(
                    new[] { "backup.ps1" },
                    "-BackupName \"" + backupName + "\"",
                    false,
                    backupPassword);
                backupPassword = null;
            }
        }

        private void RestoreBackup()
        {
            string backupDirectory = Path.Combine(_root, "customer-data", "backups");
            using (var dialog = new OpenFileDialog())
            {
                dialog.Title = "Select an encrypted Aegis database backup";
                dialog.InitialDirectory = Directory.Exists(backupDirectory) ? backupDirectory : _root;
                dialog.Filter = "Encrypted Aegis backups (*.aegisbackup)|*.aegisbackup";
                dialog.CheckFileExists = true;
                dialog.Multiselect = false;
                if (dialog.ShowDialog(this) != DialogResult.OK)
                {
                    return;
                }

                DialogResult confirmation = MessageBox.Show(
                    "Restoring replaces the current full database, including all users and settings. A safety backup will be created first. Continue?",
                    "Restore Aegis database",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning);
                if (confirmation != DialogResult.Yes)
                {
                    return;
                }

                string ignoredBackupName;
                string backupPassword;
                if (!PromptForBackupCredentials("Unlock selected backup", false, out ignoredBackupName, out backupPassword))
                {
                    return;
                }
                RunScripts(
                    new[] { "restore-backup.ps1" },
                    "-BackupPath \"" + dialog.FileName + "\" -Confirmed",
                    false,
                    backupPassword);
                backupPassword = null;
            }
        }

        private void RecoverAdminPassword()
        {
            string recoveryPayload = null;
            using (var dialog = new Form())
            {
                dialog.Text = "Recover administrator password";
                dialog.FormBorderStyle = FormBorderStyle.FixedDialog;
                dialog.StartPosition = FormStartPosition.CenterParent;
                dialog.ClientSize = new Size(450, 320);
                dialog.MinimizeBox = false;
                dialog.MaximizeBox = false;
                dialog.ShowInTaskbar = false;
                dialog.Font = Font;

                var instructions = new Label
                {
                    Text = "Enter the email you use to sign in. This only changes an administrator account that still has the development default password. Use 16+ characters; four unrelated words can be easier to remember.",
                    AutoSize = false,
                    Location = new Point(16, 12),
                    Size = new Size(418, 54)
                };
                var emailLabel = new Label { Text = "Administrator email", AutoSize = true, Location = new Point(16, 73) };
                var emailBox = new TextBox { Location = new Point(16, 95), Size = new Size(418, 24), MaxLength = 320 };
                var passwordLabel = new Label { Text = "New password (maximum 72 UTF-8 bytes)", AutoSize = true, Location = new Point(16, 128) };
                var passwordBox = new TextBox
                {
                    Location = new Point(16, 150),
                    Size = new Size(418, 24),
                    MaxLength = 72,
                    UseSystemPasswordChar = true
                };
                var confirmationLabel = new Label { Text = "Confirm new password", AutoSize = true, Location = new Point(16, 183) };
                var confirmationBox = new TextBox
                {
                    Location = new Point(16, 205),
                    Size = new Size(418, 24),
                    MaxLength = 72,
                    UseSystemPasswordChar = true
                };
                var continueButton = new Button { Text = "Recover", Location = new Point(264, 264), Size = new Size(80, 30) };
                var cancelButton = new Button
                {
                    Text = "Cancel",
                    Location = new Point(354, 264),
                    Size = new Size(80, 30),
                    DialogResult = DialogResult.Cancel
                };
                continueButton.Click += delegate
                {
                    string email = emailBox.Text.Trim();
                    string password = passwordBox.Text;
                    if (String.IsNullOrWhiteSpace(email))
                    {
                        MessageBox.Show("Enter the administrator email used to sign in.", "Missing administrator email", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        emailBox.Focus();
                        return;
                    }
                    if (new StringInfo(password).LengthInTextElements < 16 || Encoding.UTF8.GetByteCount(password) > 72)
                    {
                        MessageBox.Show("Use at least 16 characters and no more than 72 UTF-8 bytes. Four unrelated words can be easier to remember.", "Invalid password", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        passwordBox.Focus();
                        return;
                    }
                    if (!String.Equals(password, confirmationBox.Text, StringComparison.Ordinal))
                    {
                        MessageBox.Show("The passwords do not match.", "Invalid password", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        confirmationBox.Focus();
                        return;
                    }

                    string request = email + "\n" + password + "\n" + confirmationBox.Text;
                    recoveryPayload = Convert.ToBase64String(Encoding.UTF8.GetBytes(request));
                    dialog.DialogResult = DialogResult.OK;
                    dialog.Close();
                };
                dialog.Controls.Add(instructions);
                dialog.Controls.Add(emailLabel);
                dialog.Controls.Add(emailBox);
                dialog.Controls.Add(passwordLabel);
                dialog.Controls.Add(passwordBox);
                dialog.Controls.Add(confirmationLabel);
                dialog.Controls.Add(confirmationBox);
                dialog.Controls.Add(continueButton);
                dialog.Controls.Add(cancelButton);
                dialog.AcceptButton = continueButton;
                dialog.CancelButton = cancelButton;

                if (dialog.ShowDialog(this) != DialogResult.OK)
                {
                    passwordBox.Clear();
                    confirmationBox.Clear();
                    return;
                }
                passwordBox.Clear();
                confirmationBox.Clear();
            }

            RunScripts(
                new[] { "reset-admin-password.ps1" },
                "-FromLauncher",
                false,
                recoveryPayload,
                "Administrator password updated. Next choose Install / Update to restart Aegis.");
            recoveryPayload = null;
        }

        private bool PromptForBackupCredentials(
            string title,
            bool includeName,
            out string backupName,
            out string backupPassword)
        {
            backupName = String.Empty;
            backupPassword = String.Empty;
            using (var dialog = new Form())
            {
                dialog.Text = title;
                dialog.FormBorderStyle = FormBorderStyle.FixedDialog;
                dialog.StartPosition = FormStartPosition.CenterParent;
                dialog.ClientSize = new Size(410, includeName ? 300 : 250);
                dialog.MinimizeBox = false;
                dialog.MaximizeBox = false;
                dialog.ShowInTaskbar = false;
                dialog.Font = Font;

                var instructions = new Label
                {
                    Text = "Use 16-256 printable ASCII characters. Four unrelated words joined with hyphens can be easier to remember. Aegis does not store this password.",
                    AutoSize = false,
                    Location = new Point(16, 12),
                    Size = new Size(378, 46)
                };
                dialog.Controls.Add(instructions);

                int top = 64;
                TextBox nameBox = null;
                if (includeName)
                {
                    var nameLabel = new Label { Text = "Backup name", AutoSize = true, Location = new Point(16, top) };
                    nameBox = new TextBox
                    {
                        Location = new Point(16, top + 22),
                        Size = new Size(378, 24),
                        MaxLength = 48,
                        Text = "backup-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture)
                    };
                    dialog.Controls.Add(nameLabel);
                    dialog.Controls.Add(nameBox);
                    top += 56;
                }

                var passwordLabel = new Label { Text = "Encryption password", AutoSize = true, Location = new Point(16, top) };
                var passwordBox = new TextBox
                {
                    Location = new Point(16, top + 22),
                    Size = new Size(378, 24),
                    MaxLength = 256,
                    UseSystemPasswordChar = true
                };
                var confirmationLabel = new Label { Text = "Confirm password", AutoSize = true, Location = new Point(16, top + 54) };
                var confirmationBox = new TextBox
                {
                    Location = new Point(16, top + 76),
                    Size = new Size(378, 24),
                    MaxLength = 256,
                    UseSystemPasswordChar = true
                };
                var okButton = new Button { Text = "Continue", Location = new Point(216, top + 116), Size = new Size(84, 30) };
                var cancelButton = new Button
                {
                    Text = "Cancel",
                    Location = new Point(310, top + 116),
                    Size = new Size(84, 30),
                    DialogResult = DialogResult.Cancel
                };
                okButton.Click += delegate
                {
                    string value = passwordBox.Text;
                    if (!Regex.IsMatch(value, @"^[\x20-\x7E]{16,256}$"))
                    {
                        MessageBox.Show("Use 16-256 printable ASCII characters.", "Invalid backup password", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        passwordBox.Focus();
                        return;
                    }
                    if (!String.Equals(value, confirmationBox.Text, StringComparison.Ordinal))
                    {
                        MessageBox.Show("The passwords do not match.", "Invalid backup password", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        confirmationBox.Focus();
                        return;
                    }
                    if (includeName && !Regex.IsMatch(nameBox.Text.Trim(), @"^[A-Za-z0-9][A-Za-z0-9._@ -]{0,47}$"))
                    {
                        MessageBox.Show("Use a backup name beginning with a letter or number, up to 48 characters.", "Invalid backup name", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        nameBox.Focus();
                        return;
                    }
                    dialog.DialogResult = DialogResult.OK;
                    dialog.Close();
                };
                dialog.Controls.Add(passwordLabel);
                dialog.Controls.Add(passwordBox);
                dialog.Controls.Add(confirmationLabel);
                dialog.Controls.Add(confirmationBox);
                dialog.Controls.Add(okButton);
                dialog.Controls.Add(cancelButton);
                dialog.AcceptButton = okButton;
                dialog.CancelButton = cancelButton;

                if (dialog.ShowDialog(this) != DialogResult.OK)
                {
                    passwordBox.Clear();
                    confirmationBox.Clear();
                    return false;
                }

                backupName = includeName ? nameBox.Text.Trim() : "before-restore";
                backupPassword = passwordBox.Text;
                passwordBox.Clear();
                confirmationBox.Clear();
                return true;
            }
        }

        private void TrustLocalCertificate()
        {
            string fingerprint;
            try
            {
                fingerprint = GetLocalCaFingerprint();
            }
            catch (IOException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }
            catch (CryptographicException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }
            catch (InvalidOperationException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }

            DialogResult result = MessageBox.Show(
                "Trust this installation's local CA for only your current Windows account?\n\nIt can authenticate certificates issued by this Aegis CA. The CA signing key is not included in the ZIP and is discarded after certificate creation. Restart Edge after trusting it.\n\nSHA-256 fingerprint:\n" + fingerprint,
                "Trust local Aegis HTTPS certificate",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning);
            if (result == DialogResult.Yes)
            {
                RunScripts(
                    new[] { "manage-https-trust.ps1" },
                    "-Action Trust -ExpectedSha256 \"" + fingerprint + "\"",
                    false);
            }
        }

        private void RemoveLocalCertificateTrust()
        {
            string fingerprint;
            try
            {
                fingerprint = GetLocalCaFingerprint();
            }
            catch (IOException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }
            catch (CryptographicException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }
            catch (InvalidOperationException exception)
            {
                ShowTrustError(exception.Message);
                return;
            }

            DialogResult result = MessageBox.Show(
                "Remove this Aegis CA from the trusted root store for your current Windows account?\n\nSHA-256 fingerprint:\n" + fingerprint,
                "Remove local HTTPS trust",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning);
            if (result == DialogResult.Yes)
            {
                RunScripts(
                    new[] { "manage-https-trust.ps1" },
                    "-Action Remove -ExpectedSha256 \"" + fingerprint + "\"",
                    false);
            }
        }

        private string GetLocalCaFingerprint()
        {
            string certificatePath = Path.Combine(_root, "customer-data", "tls", "ca.crt");
            if (!File.Exists(certificatePath))
            {
                throw new IOException("The local Aegis CA certificate was not found.");
            }
            using (var certificate = new X509Certificate2(certificatePath))
            {
                if (!String.Equals(certificate.Subject, "CN=Aegis-Local-Localhost-CA", StringComparison.OrdinalIgnoreCase) ||
                    !String.Equals(certificate.Issuer, certificate.Subject, StringComparison.OrdinalIgnoreCase))
                {
                    throw new InvalidOperationException("The certificate is not the expected self-signed Aegis local CA.");
                }
                bool isCertificateAuthority = false;
                foreach (X509Extension extension in certificate.Extensions)
                {
                    var constraints = extension as X509BasicConstraintsExtension;
                    if (constraints != null && constraints.CertificateAuthority)
                    {
                        isCertificateAuthority = true;
                        break;
                    }
                }
                if (!isCertificateAuthority)
                {
                    throw new InvalidOperationException("The certificate is not allowed to sign certificates.");
                }
                bool canSignCertificates = false;
                foreach (X509Extension extension in certificate.Extensions)
                {
                    var keyUsage = extension as X509KeyUsageExtension;
                    if (keyUsage != null && (keyUsage.KeyUsages & X509KeyUsageFlags.KeyCertSign) != 0)
                    {
                        canSignCertificates = true;
                        break;
                    }
                }
                if (!canSignCertificates)
                {
                    throw new InvalidOperationException("The certificate is not allowed to sign certificates.");
                }
                DateTime utcNow = DateTime.UtcNow;
                if (utcNow < certificate.NotBefore.ToUniversalTime() || utcNow > certificate.NotAfter.ToUniversalTime())
                {
                    throw new InvalidOperationException("The local Aegis CA certificate is not currently valid.");
                }

                using (SHA256 hasher = SHA256.Create())
                {
                    byte[] fingerprint = hasher.ComputeHash(certificate.RawData);
                    return BitConverter.ToString(fingerprint).Replace("-", String.Empty);
                }
            }
        }

        private void ShowTrustError(string message)
        {
            MessageBox.Show(message, "Cannot verify Aegis certificate", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }

        private void RunScripts(string[] scripts, string arguments, bool openDashboard, string standardInput = null, string successMessage = null)
        {
            _busy = true;
            _progress.Style = ProgressBarStyle.Marquee;
            _progress.MarqueeAnimationSpeed = 25;
            _progress.Value = 0;
            _status.ForeColor = Color.FromArgb(25, 102, 170);
            _status.Text = "Working... Docker may download or build several images on the first run.";
            _activity.Clear();
            RefreshControlsWhileBusy();

            var worker = new Thread(delegate()
            {
                int exitCode = 0;
                string failedScript = null;
                string error = null;
                try
                {
                    foreach (string scriptName in scripts)
                    {
                        string scriptPath = Path.Combine(_root, scriptName);
                        if (!File.Exists(scriptPath))
                        {
                            exitCode = 1;
                            failedScript = scriptName;
                            error = "Required script was not found: " + scriptPath;
                            AppendOutput(error);
                            break;
                        }

                        string powershell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
                        if (!File.Exists(powershell))
                        {
                            exitCode = 1;
                            error = "Windows PowerShell 5.1 is required.";
                            AppendOutput(error);
                            break;
                        }

                        AppendOutput("Running " + scriptName);
                        var startInfo = new ProcessStartInfo
                        {
                            FileName = powershell,
                            Arguments = "-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"" + scriptPath + "\" " + arguments,
                            WorkingDirectory = _root,
                            UseShellExecute = false,
                            CreateNoWindow = true,
                            RedirectStandardOutput = true,
                            RedirectStandardError = true,
                            RedirectStandardInput = standardInput != null
                        };
                        using (Process process = new Process())
                        {
                            process.StartInfo = startInfo;
                            process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs eventArgs)
                            {
                                AppendOutput(eventArgs.Data);
                            };
                            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs eventArgs)
                            {
                                AppendOutput(eventArgs.Data);
                            };
                            process.Start();
                            process.BeginOutputReadLine();
                            process.BeginErrorReadLine();
                            if (standardInput != null)
                            {
                                process.StandardInput.WriteLine(standardInput);
                                process.StandardInput.Close();
                                standardInput = null;
                            }
                            process.WaitForExit();
                            process.WaitForExit();
                            exitCode = process.ExitCode;
                        }
                        if (exitCode != 0)
                        {
                            failedScript = scriptName;
                            break;
                        }
                    }
                }
                catch (Exception exception)
                {
                    exitCode = 1;
                    error = exception.Message;
                    AppendOutput("ERROR: " + error);
                }

                BeginInvoke(new Action(delegate
                {
                    _busy = false;
                    _progress.Style = ProgressBarStyle.Blocks;
                    _progress.MarqueeAnimationSpeed = 0;
                    RefreshState();
                    if (exitCode == 0)
                    {
                        _progress.Value = 100;
                        string completionMessage = successMessage ?? "Operation completed successfully.";
                        _status.Text = completionMessage;
                        AppendOutput(completionMessage);
                        if (openDashboard)
                        {
                            OpenUrl(DashboardUrl);
                        }
                    }
                    else
                    {
                        _progress.Value = 0;
                        _status.ForeColor = Color.FromArgb(170, 52, 52);
                        _status.Text = "Operation failed" + (failedScript == null ? String.Empty : " (" + failedScript + ")");
                        MessageBox.Show(
                            error ?? ("The operation failed with exit code " + exitCode + ". Review the activity log for details."),
                            "Aegis operation failed",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error);
                    }
                    RefreshControlsWhileBusy();
                }));
            });
            worker.IsBackground = true;
            worker.Start();
        }

        private void RefreshControlsWhileBusy()
        {
            _installButton.Enabled = !_busy;
            _startButton.Enabled = _installed && !_busy;
            _stopButton.Enabled = _installed && !_busy;
            _backupButton.Enabled = _installed && !_busy;
            _restoreButton.Enabled = _installed && !_busy;
            _recoverButton.Enabled = _installed && !_busy;
            _dashboardButton.Enabled = _installed && !_busy;
            _releasesButton.Enabled = !_busy;
            bool hasLocalCa = File.Exists(Path.Combine(_root, "customer-data", "tls", "ca.crt"));
            _trustButton.Enabled = hasLocalCa && !_busy;
            _removeTrustButton.Enabled = hasLocalCa && !_busy;
            _email.Enabled = !_busy;
        }

        private void AppendOutput(string line)
        {
            if (line == null || IsDisposed)
            {
                return;
            }
            if (InvokeRequired)
            {
                BeginInvoke(new Action<string>(AppendOutput), line);
                return;
            }

            const string prefix = "[AEGIS_PROGRESS:";
            if (line.StartsWith(prefix, StringComparison.Ordinal))
            {
                int closingBracket = line.IndexOf(']');
                int percent;
                if (closingBracket > prefix.Length &&
                    int.TryParse(line.Substring(prefix.Length, closingBracket - prefix.Length), NumberStyles.Integer, CultureInfo.InvariantCulture, out percent))
                {
                    string message = line.Substring(closingBracket + 1).Trim();
                    _status.Text = message;
                    _status.ForeColor = Color.FromArgb(25, 102, 170);
                    if (message.IndexOf("Building Docker images", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        _progress.Style = ProgressBarStyle.Marquee;
                        _progress.MarqueeAnimationSpeed = 25;
                    }
                    else
                    {
                        _progress.Style = ProgressBarStyle.Blocks;
                        _progress.MarqueeAnimationSpeed = 0;
                        _progress.Value = Math.Max(_progress.Minimum, Math.Min(_progress.Maximum, percent));
                    }
                    line = message;
                }
            }
            _activity.AppendText(line + Environment.NewLine);
            _activity.SelectionStart = _activity.TextLength;
            _activity.ScrollToCaret();
        }

        private void OpenUrl(string url)
        {
            try
            {
                Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
            }
            catch (Exception exception)
            {
                MessageBox.Show("Could not open the browser: " + exception.Message, "Aegis", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        private void OnFormClosing(object sender, FormClosingEventArgs eventArgs)
        {
            if (_busy)
            {
                eventArgs.Cancel = true;
                MessageBox.Show("Wait for the current operation to finish before closing Aegis.", "Aegis is busy", MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        }
    }
}
