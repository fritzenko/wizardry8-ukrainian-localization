using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Wizardry 8 — Українізатор")]
[assembly: AssemblyDescription("Повна українська локалізація Wizardry 8 (100% текстів, 30 нативних шрифтів, UI-графіка)")]
[assembly: AssemblyProduct("Wizardry 8 — Українізатор")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

namespace Wiz8UkInstaller
{
    // =========================================================================
    // Embedded Patch Payload (WIZ8UK01)
    // =========================================================================

    internal sealed class ExeDiffHunk
    {
        public int Offset;
        public byte[] ExpectedOrig;
        public byte[] Patched;
    }

    internal sealed class UkPatchPayload
    {
        public string Version;
        public int TotalEntries;
        public byte[] OrigExeSha256;
        public byte[] PatchedExeSha256;
        public List<ExeDiffHunk> ExeHunks = new List<ExeDiffHunk>();
        public byte[] Patch002Sha256;
        public byte[] Patch002Data;

        private static UkPatchPayload _cached;

        public static UkPatchPayload LoadEmbedded()
        {
            if (_cached == null) _cached = ReadEmbedded();
            return _cached;
        }

        private static UkPatchPayload ReadEmbedded()
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            Stream raw = asm.GetManifestResourceStream("uk_patch_payload.dat");
            if (raw == null)
            {
                string[] names = asm.GetManifestResourceNames();
                for (int i = 0; i < names.Length; i++)
                {
                    if (names[i].EndsWith("uk_patch_payload.dat", StringComparison.OrdinalIgnoreCase))
                    {
                        raw = asm.GetManifestResourceStream(names[i]);
                        break;
                    }
                }
            }
            if (raw == null)
                throw new InvalidOperationException("Внутрішній ресурс uk_patch_payload.dat не знайдено у виконуваному файлі.");

            using (raw)
            using (GZipStream gz = new GZipStream(raw, CompressionMode.Decompress))
            using (MemoryStream ms = new MemoryStream())
            {
                gz.CopyTo(ms);
                ms.Position = 0;
                using (BinaryReader br = new BinaryReader(ms, Encoding.UTF8))
                {
                    string magic = Encoding.ASCII.GetString(br.ReadBytes(8));
                    if (magic != "WIZ8UK01")
                        throw new InvalidDataException("Невірний формат пакету локалізації: " + magic);

                    UkPatchPayload p = new UkPatchPayload();
                    ushort vlen = br.ReadUInt16();
                    p.Version = Encoding.UTF8.GetString(br.ReadBytes(vlen));
                    p.TotalEntries = (int)br.ReadUInt32();

                    // Section 1: Wiz8.exe binary delta
                    p.OrigExeSha256 = br.ReadBytes(32);
                    p.PatchedExeSha256 = br.ReadBytes(32);
                    uint hunkCount = br.ReadUInt32();
                    for (uint i = 0; i < hunkCount; i++)
                    {
                        ExeDiffHunk h = new ExeDiffHunk();
                        h.Offset = (int)br.ReadUInt32();
                        ushort len = br.ReadUInt16();
                        h.ExpectedOrig = br.ReadBytes(len);
                        h.Patched = br.ReadBytes(len);
                        p.ExeHunks.Add(h);
                    }

                    // Section 2: Patches/PATCH.002
                    int p2Len = (int)br.ReadUInt32();
                    p.Patch002Sha256 = br.ReadBytes(32);
                    p.Patch002Data = br.ReadBytes(p2Len);

                    if (!BytesEqual(ComputeSha256(p.Patch002Data), p.Patch002Sha256))
                        throw new InvalidDataException("Контрольна сума вбудованого PATCH.002 пошкоджена.");

                    return p;
                }
            }
        }

        public static byte[] ComputeSha256(byte[] data)
        {
            using (SHA256 sha = SHA256.Create())
                return sha.ComputeHash(data);
        }

        public static bool BytesEqual(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length) return false;
            for (int i = 0; i < a.Length; i++)
                if (a[i] != b[i]) return false;
            return true;
        }
    }

    // =========================================================================
    // Game Path Detection & Safe Install / Restore Engine
    // =========================================================================

    internal enum InstallState
    {
        InvalidDirectory,
        NotInstalled,
        Incomplete,             // only one of the two parts is in place (e.g. after a file check in Steam)
        InstalledWithBackup,    // the original Wiz8.exe is available
        InstalledWithoutBackup  // ... and it is not
    }

    internal static class PatchEngine
    {
        public const string BackupFolderName = "_ukrainizer_backup";
        public const string DevOrigExeName = "Wiz8.exe.orig";

        // Signature at CreateFontTranslationTable (raw 0x7ec0) in Wizardry 8 v1.2.4
        private static readonly byte[] SigPrologue = new byte[] { 0x56, 0x57, 0x8B, 0x3D, 0xA0, 0xB1 };
        private static readonly byte[] SigTableHdr = new byte[] { 0x68, 0xF8, 0x01, 0x00, 0x00, 0x66, 0xC7, 0x06, 0xFC, 0x00 };

        public static bool IsValidGameDirectory(string dir)
        {
            if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return false;
            return File.Exists(Path.Combine(dir, "Wiz8.exe"))
                && File.Exists(Path.Combine(dir, @"Data\DATA.SLF"));
        }

        public static bool IsGameRunning()
        {
            try
            {
                if (Process.GetProcessesByName("Wiz8").Length > 0) return true;
                if (Process.GetProcessesByName("3DSetup").Length > 0) return true;
            }
            catch { }
            return false;
        }

        private static byte[] ReadIfExists(string path)
        {
            return File.Exists(path) ? File.ReadAllBytes(path) : null;
        }

        private static bool IsExactOriginal(byte[] exe, UkPatchPayload payload)
        {
            return exe != null && UkPatchPayload.BytesEqual(UkPatchPayload.ComputeSha256(exe), payload.OrigExeSha256);
        }

        // An unpatched build that differs elsewhere but has the expected bytes at every place we change.
        private static bool IsCompatibleOriginal(byte[] exe, UkPatchPayload payload)
        {
            if (exe == null || IsExePatchedWithUkrainian(exe)) return false;
            for (int i = 0; i < payload.ExeHunks.Count; i++)
                if (!MatchAt(exe, payload.ExeHunks[i].Offset, payload.ExeHunks[i].ExpectedOrig)) return false;
            return true;
        }

        // Returns the untouched Wiz8.exe for this folder, or null. Every candidate is checked, so a wrong
        // file in the backup folder is never used.
        public static byte[] FindOriginalExe(string gameDir, UkPatchPayload payload)
        {
            byte[] current = ReadIfExists(Path.Combine(gameDir, "Wiz8.exe"));
            if (current == null) return null;
            if (!IsExePatchedWithUkrainian(current))
                return (IsExactOriginal(current, payload) || IsCompatibleOriginal(current, payload)) ? current : null;

            byte[] own = ReadIfExists(Path.Combine(gameDir, Path.Combine(BackupFolderName, "Wiz8.exe")));
            if (IsExactOriginal(own, payload)) return own;
            byte[] dev = ReadIfExists(Path.Combine(gameDir, DevOrigExeName));
            if (IsExactOriginal(dev, payload)) return dev;

            // No backup: put the original bytes back. This also undoes v1.0.0.
            byte[] undone = (byte[])current.Clone();
            for (int i = 0; i < payload.ExeHunks.Count; i++)
            {
                ExeDiffHunk h = payload.ExeHunks[i];
                if (h.Offset + h.ExpectedOrig.Length > undone.Length) break;
                Buffer.BlockCopy(h.ExpectedOrig, 0, undone, h.Offset, h.ExpectedOrig.Length);
            }
            if (IsExactOriginal(undone, payload)) return undone;

            if (IsCompatibleOriginal(own, payload)) return own;
            if (IsCompatibleOriginal(dev, payload)) return dev;
            return null;
        }

        public static bool IsExePatchedWithUkrainian(byte[] exeBytes)
        {
            if (exeBytes == null || exeBytes.Length < 0x86C0) return false;
            if (!MatchAt(exeBytes, 0x7EC0, SigPrologue) || !MatchAt(exeBytes, 0x7ECE, SigTableHdr))
                return false;

            // Scan slots inside CreateFontTranslationTable (0x7ed0..0x86c0)
            int slotIdx = 0;
            int p = 0x7ED0;
            ushort slot93 = 0;
            ushort slot154 = 0;
            while (p < 0x86C0)
            {
                if (exeBytes[p] == 0x66 && exeBytes[p + 1] == 0xC7 && exeBytes[p + 2] == 0x00)
                {
                    ushort val = BitConverter.ToUInt16(exeBytes, p + 3);
                    if (slotIdx == 93) slot93 = val;
                    if (slotIdx == 154) slot154 = val;
                    slotIdx++;
                    p += 5;
                }
                else
                {
                    p++;
                }
            }
            // Patched table clears Latin-1 slot 93 to 0xFFFE and writes CP1251 'А' (0x00C0) into slot 154
            return slotIdx == 251 && slot93 == 0xFFFE && slot154 == 0x00C0;
        }

        public static InstallState GetInstallState(string gameDir)
        {
            if (!IsValidGameDirectory(gameDir))
                return InstallState.InvalidDirectory;

            bool exePatched = false;
            bool hasPatch002 = File.Exists(Path.Combine(gameDir, @"Patches\PATCH.002"));
            try
            {
                byte[] exeBytes = File.ReadAllBytes(Path.Combine(gameDir, "Wiz8.exe"));
                exePatched = IsExePatchedWithUkrainian(exeBytes);
            }
            catch
            {
                return InstallState.InvalidDirectory;
            }

            if (!exePatched && !hasPatch002)
                return InstallState.NotInstalled;
            if (exePatched != hasPatch002)
                return InstallState.Incomplete;

            return (FindOriginalExe(gameDir, UkPatchPayload.LoadEmbedded()) != null)
                ? InstallState.InstalledWithBackup : InstallState.InstalledWithoutBackup;
        }

        // True if the installed files are exactly the ones in this installer.
        public static bool IsCurrentVersion(string gameDir)
        {
            try
            {
                UkPatchPayload payload = UkPatchPayload.LoadEmbedded();
                byte[] patch = ReadIfExists(Path.Combine(gameDir, @"Patches\PATCH.002"));
                byte[] exe = ReadIfExists(Path.Combine(gameDir, "Wiz8.exe"));
                if (patch == null || exe == null) return false;
                for (int i = 0; i < payload.ExeHunks.Count; i++)
                    if (!MatchAt(exe, payload.ExeHunks[i].Offset, payload.ExeHunks[i].Patched)) return false;
                return UkPatchPayload.BytesEqual(UkPatchPayload.ComputeSha256(patch), payload.Patch002Sha256);
            }
            catch { return false; }
        }

        public static string AutoDetectGameDirectory()
        {
            List<string> candidates = new List<string>();

            // 1. Directory containing this installer (and parents)
            try
            {
                string exeDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
                if (!string.IsNullOrEmpty(exeDir))
                {
                    candidates.Add(exeDir);
                    DirectoryInfo p1 = Directory.GetParent(exeDir);
                    if (p1 != null)
                    {
                        candidates.Add(p1.FullName);
                        if (p1.Parent != null) candidates.Add(p1.Parent.FullName);
                    }
                }
            }
            catch { }

            // 2. Steam Registry + libraryfolders.vdf
            foreach (string steamRoot in GetSteamRoots())
            {
                candidates.Add(Path.Combine(steamRoot, @"steamapps\common\Wizardry8"));
                candidates.Add(Path.Combine(steamRoot, @"steamapps\common\Wizardry 8"));
                string vdfPath = Path.Combine(steamRoot, @"steamapps\libraryfolders.vdf");
                if (File.Exists(vdfPath))
                {
                    try
                    {
                        string vdf = File.ReadAllText(vdfPath, Encoding.UTF8);
                        MatchCollection mc = Regex.Matches(vdf, "\"path\"\\s+\"([^\"]+)\"", RegexOptions.IgnoreCase);
                        foreach (Match m in mc)
                        {
                            string libPath = m.Groups[1].Value.Replace(@"\\", @"\");
                            candidates.Add(Path.Combine(libPath, @"steamapps\common\Wizardry8"));
                            candidates.Add(Path.Combine(libPath, @"steamapps\common\Wizardry 8"));
                        }
                    }
                    catch { }
                }
            }

            // 3. GOG Registry
            string[] gogRoots = new string[]
            {
                @"SOFTWARE\WOW6432Node\GOG.com\Games",
                @"SOFTWARE\GOG.com\Games"
            };
            for (int r = 0; r < gogRoots.Length; r++)
            {
                try
                {
                    using (RegistryKey rk = Registry.LocalMachine.OpenSubKey(gogRoots[r]))
                    {
                        if (rk != null)
                        {
                            string[] subs = rk.GetSubKeyNames();
                            for (int s = 0; s < subs.Length; s++)
                            {
                                using (RegistryKey gk = rk.OpenSubKey(subs[s]))
                                {
                                    if (gk == null) continue;
                                    string nm = (gk.GetValue("gameName") as string) ?? "";
                                    string pth = (gk.GetValue("path") as string) ?? "";
                                    if (nm.IndexOf("Wizardry 8", StringComparison.OrdinalIgnoreCase) >= 0 && !string.IsNullOrEmpty(pth))
                                        candidates.Add(pth);
                                }
                            }
                        }
                    }
                }
                catch { }
            }

            // 4. Common fallbacks across drives
            string[] drives = new string[] { "C", "D", "E", "F", "G" };
            string[] suffixes = new string[]
            {
                @":\Program Files (x86)\Steam\steamapps\common\Wizardry8",
                @":\Program Files\Steam\steamapps\common\Wizardry8",
                @":\SteamLibrary\steamapps\common\Wizardry8",
                @":\Games\SteamLibrary\steamapps\common\Wizardry8",
                @":\Games\Wizardry8",
                @":\Games\Wizardry 8",
                @":\GOG Games\Wizardry 8",
                @":\Program Files (x86)\GOG Galaxy\Games\Wizardry 8"
            };
            for (int d = 0; d < drives.Length; d++)
                for (int s = 0; s < suffixes.Length; s++)
                    candidates.Add(drives[d] + suffixes[s]);

            for (int i = 0; i < candidates.Count; i++)
            {
                if (IsValidGameDirectory(candidates[i]))
                    return Path.GetFullPath(candidates[i]);
            }
            return "";
        }

        private static List<string> GetSteamRoots()
        {
            List<string> roots = new List<string>();
            try
            {
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(@"Software\Valve\Steam"))
                {
                    if (k != null)
                    {
                        string v = k.GetValue("SteamPath") as string;
                        if (!string.IsNullOrEmpty(v)) roots.Add(v.Replace('/', '\\'));
                    }
                }
            }
            catch { }
            try
            {
                using (RegistryKey k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\WOW6432Node\Valve\Steam"))
                {
                    if (k != null)
                    {
                        string v = k.GetValue("InstallPath") as string;
                        if (!string.IsNullOrEmpty(v)) roots.Add(v.Replace('/', '\\'));
                    }
                }
            }
            catch { }
            try
            {
                using (RegistryKey k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Valve\Steam"))
                {
                    if (k != null)
                    {
                        string v = k.GetValue("InstallPath") as string;
                        if (!string.IsNullOrEmpty(v)) roots.Add(v.Replace('/', '\\'));
                    }
                }
            }
            catch { }
            return roots;
        }

        private static bool MatchAt(byte[] buf, int offset, byte[] pattern)
        {
            if (offset < 0 || offset + pattern.Length > buf.Length) return false;
            for (int i = 0; i < pattern.Length; i++)
                if (buf[offset + i] != pattern[i]) return false;
            return true;
        }

        private static void ReplaceFileAtomic(string tempFile, string destFile)
        {
            string dir = Path.GetDirectoryName(destFile);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);
            if (File.Exists(destFile))
            {
                File.SetAttributes(destFile, FileAttributes.Normal); // a read-only file cannot be deleted
                File.Delete(destFile);
            }
            File.Move(tempFile, destFile);
        }

        public static void Install(string gameDir, Action<int, string> report)
        {
            if (!IsValidGameDirectory(gameDir))
                throw new DirectoryNotFoundException("У вказаній теці не знайдено файлів Wizardry 8 (Wiz8.exe та Data\\DATA.SLF).");
            if (IsGameRunning())
                throw new InvalidOperationException("Гра Wizardry 8 (Wiz8.exe) зараз запущена. Закрийте її перед встановленням.");

            report(5, "Розпакування пакету української локалізації...");
            UkPatchPayload payload = UkPatchPayload.LoadEmbedded();
            report(18, string.Format("Пакет v{0} завантажено ({1:N0} перекладених записів, 30 шрифтів, UI-графіка).",
                payload.Version, payload.TotalEntries));

            // Step 1: find the untouched Wiz8.exe and patch it in memory. Nothing is written until this works.
            report(25, "1/3 Перевірка Wiz8.exe та резервної копії...");
            string exePath = Path.Combine(gameDir, "Wiz8.exe");
            string patch002Path = Path.Combine(gameDir, @"Patches\PATCH.002");
            string backupDir = Path.Combine(gameDir, BackupFolderName);
            string backupExe = Path.Combine(backupDir, "Wiz8.exe");
            string backupPatch = Path.Combine(backupDir, "PATCH.002");

            bool wasPatched = IsExePatchedWithUkrainian(File.ReadAllBytes(exePath));
            byte[] original = FindOriginalExe(gameDir, payload);
            if (original == null)
            {
                throw new InvalidDataException(wasPatched
                    ? "Wiz8.exe уже змінено, а його оригінал не знайдено.\r\n" +
                      "Виконайте перевірку цілісності файлів у Steam / GOG, а потім запустіть інсталятор знову."
                    : "Цей Wiz8.exe не підходить: потрібна Wizardry 8 v1.2.4 (Steam або GOG) без сторонніх змін.\r\n" +
                      "Виконайте перевірку цілісності файлів у Steam / GOG, а потім запустіть інсталятор знову.\r\n" +
                      "Файли гри не змінено.");
            }

            byte[] exeBuf = (byte[])original.Clone();
            for (int i = 0; i < payload.ExeHunks.Count; i++)
            {
                ExeDiffHunk h = payload.ExeHunks[i];
                Buffer.BlockCopy(h.Patched, 0, exeBuf, h.Offset, h.Patched.Length);
            }
            if (IsExactOriginal(original, payload)
                && !UkPatchPayload.BytesEqual(UkPatchPayload.ComputeSha256(exeBuf), payload.PatchedExeSha256))
                throw new InvalidDataException("Контрольна сума зміненого Wiz8.exe не збігається. Файли гри не змінено.");
            if (!IsExePatchedWithUkrainian(exeBuf)) // a build we could not recognise (and undo) afterwards
                throw new InvalidDataException("Цей Wiz8.exe не підходить: потрібна Wizardry 8 v1.2.4 (Steam або GOG). Файли гри не змінено.");

            // Somebody else's PATCH.002 (another mod): keep it, Restore puts it back.
            bool foreignPatch = !wasPatched && File.Exists(patch002Path) && !Directory.Exists(backupDir)
                && !UkPatchPayload.BytesEqual(UkPatchPayload.ComputeSha256(File.ReadAllBytes(patch002Path)), payload.Patch002Sha256);

            string tmpBak = backupExe + ".uktmp";
            string tmpExe = exePath + ".uktmp";
            string tmpP2 = patch002Path + ".uktmp";
            try
            {
                if (!UkPatchPayload.BytesEqual(ReadIfExists(backupExe), original))
                {
                    Directory.CreateDirectory(backupDir);
                    File.WriteAllBytes(tmpBak, original);
                    ReplaceFileAtomic(tmpBak, backupExe);
                }
                report(32, "   [OK] Резервна копія: " + BackupFolderName + "\\Wiz8.exe");
                if (foreignPatch)
                {
                    File.Copy(patch002Path, backupPatch, false);
                    report(36, "   [OK] Наявний сторонній PATCH.002 збережено: " + BackupFolderName + "\\PATCH.002");
                }

                // Step 2: write both new files next to the old ones, then swap them
                report(42, "2/3 Запис Patches\\PATCH.002 (30 шрифтів, UI, усі тексти й діалоги)...");
                Directory.CreateDirectory(Path.GetDirectoryName(patch002Path));
                File.WriteAllBytes(tmpP2, payload.Patch002Data);
                if (!UkPatchPayload.BytesEqual(UkPatchPayload.ComputeSha256(File.ReadAllBytes(tmpP2)), payload.Patch002Sha256))
                    throw new IOException("Помилка перевірки цілісності записаного Patches\\PATCH.002.");
                File.WriteAllBytes(tmpExe, exeBuf);

                ReplaceFileAtomic(tmpP2, patch002Path);
                report(70, string.Format("   [OK] Patches\\PATCH.002 встановлено ({0:N0} байт, SHA-256 підтверджено).", payload.Patch002Data.Length));

                report(78, "3/3 Патч Wiz8.exe (таблиця українських символів, системні рядки, українська клавіатура)...");
                ReplaceFileAtomic(tmpExe, exePath);
                report(95, string.Format("   [OK] Wiz8.exe оновлено ({0} блоків).", payload.ExeHunks.Count));
            }
            catch (UnauthorizedAccessException ex)
            {
                throw new UnauthorizedAccessException(ex.Message + "\r\n\r\nСпробуйте запустити інсталятор від імені адміністратора.");
            }
            finally
            {
                TryDelete(tmpBak);
                TryDelete(tmpExe);
                TryDelete(tmpP2);
            }
            report(100, "Готово! Українізатор Wizardry 8 (v" + payload.Version + ") успішно встановлено!");
        }

        private static void TryDelete(string path)
        {
            try { if (File.Exists(path)) File.Delete(path); } catch { }
        }

        public static void Restore(string gameDir, Action<int, string> report)
        {
            if (!IsValidGameDirectory(gameDir))
                throw new DirectoryNotFoundException("У вказаній теці не знайдено файлів Wizardry 8.");
            if (IsGameRunning())
                throw new InvalidOperationException("Гра Wizardry 8 (Wiz8.exe) зараз запущена. Закрийте її перед відновленням.");

            string exePath = Path.Combine(gameDir, "Wiz8.exe");
            string patch002Path = Path.Combine(gameDir, @"Patches\PATCH.002");
            string backupDir = Path.Combine(gameDir, BackupFolderName);
            string backupPatch = Path.Combine(backupDir, "PATCH.002");
            string tmpExe = exePath + ".uktmp";
            try
            {
                report(20, "1/2 Відновлення оригінального Wiz8.exe...");
                if (IsExePatchedWithUkrainian(File.ReadAllBytes(exePath)))
                {
                    byte[] original = FindOriginalExe(gameDir, UkPatchPayload.LoadEmbedded());
                    if (original == null)
                        throw new InvalidDataException(
                            "Оригінал Wiz8.exe не знайдено. Скористайтеся перевіркою цілісності файлів у Steam / GOG.");
                    File.WriteAllBytes(tmpExe, original);
                    ReplaceFileAtomic(tmpExe, exePath);
                    report(55, "   [ВІДНОВЛЕНО] Wiz8.exe");
                }
                else
                {
                    report(55, "   [INFO] Wiz8.exe уже без українізатора, його не змінено.");
                }

                report(70, "2/2 Видалення Patches\\PATCH.002...");
                if (File.Exists(backupPatch))
                {
                    string tmpP2 = patch002Path + ".uktmp";
                    File.Copy(backupPatch, tmpP2, true);
                    ReplaceFileAtomic(tmpP2, patch002Path);
                    report(85, "   [ВІДНОВЛЕНО] Patches\\PATCH.002, який був до українізатора");
                }
                else if (File.Exists(patch002Path))
                {
                    File.SetAttributes(patch002Path, FileAttributes.Normal);
                    File.Delete(patch002Path);
                    report(85, "   [ВИДАЛЕНО] Patches\\PATCH.002");
                }
                else
                {
                    report(85, "   [INFO] Patches\\PATCH.002 уже відсутній.");
                }
            }
            catch (UnauthorizedAccessException ex)
            {
                throw new UnauthorizedAccessException(ex.Message + "\r\n\r\nСпробуйте запустити інсталятор від імені адміністратора.");
            }
            finally
            {
                TryDelete(tmpExe);
            }

            // Clean up installer's own _ukrainizer_backup folder (keep dev Wiz8.exe.orig untouched if present)
            if (Directory.Exists(backupDir))
            {
                try { Directory.Delete(backupDir, true); } catch { }
            }

            report(100, "Готово! Оригінальну англійську версію Wizardry 8 повністю відновлено.");
        }
    }

    // =========================================================================
    // Modern Dark-Gold WinForms GUI (Wizardry 8 Theme)
    // =========================================================================

    internal sealed class MainForm : Form
    {
        private static readonly Color BgDark = Color.FromArgb(16, 18, 25);
        private static readonly Color BgCard = Color.FromArgb(24, 27, 37);
        private static readonly Color BorderSubtle = Color.FromArgb(52, 56, 72);
        private static readonly Color GoldAccent = Color.FromArgb(218, 178, 86);
        private static readonly Color GoldBright = Color.FromArgb(242, 208, 118);
        private static readonly Color CrimsonAccent = Color.FromArgb(158, 42, 42);
        private static readonly Color TextPrimary = Color.FromArgb(238, 236, 228);
        private static readonly Color TextMuted = Color.FromArgb(162, 166, 180);
        private static readonly Color StatusGreen = Color.FromArgb(92, 204, 126);
        private static readonly Color StatusAmber = Color.FromArgb(235, 188, 78);
        private static readonly Color StatusRed = Color.FromArgb(232, 92, 92);

        private TextBox _txtPath;
        private Button _btnBrowse;
        private Label _lblStatus;
        private ProgressBar _progress;
        private TextBox _txtLog;
        private Button _btnInstall;
        private Button _btnRestore;
        private Button _btnClose;
        private bool _busy;

        public MainForm()
        {
            Text = "Wizardry 8 — Українізатор v1.1";
            ClientSize = new Size(640, 520);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = BgDark;
            ForeColor = TextPrimary;
            Font = new Font("Segoe UI", 9.5f, FontStyle.Regular);

            try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); }
            catch { }

            BuildUi();

            string detected = PatchEngine.AutoDetectGameDirectory();
            if (!string.IsNullOrEmpty(detected))
            {
                _txtPath.Text = detected;
                AppendLog("Автоматично знайдено теку гри: " + detected);
            }
            else
            {
                AppendLog("Автопошук не знайшов Wizardry 8. Оберіть теку з грою кнопкою «Огляд...».");
            }
            RefreshState();
        }

        private void BuildUi()
        {
            // Header banner
            Panel header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = 92;
            header.Paint += delegate(object s, PaintEventArgs e)
            {
                Graphics g = e.Graphics;
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (LinearGradientBrush br = new LinearGradientBrush(
                    header.ClientRectangle, Color.FromArgb(28, 22, 26), Color.FromArgb(16, 18, 25), 90f))
                {
                    g.FillRectangle(br, header.ClientRectangle);
                }
                // Ukrainian subtle top accent line
                using (SolidBrush bBlue = new SolidBrush(Color.FromArgb(0, 91, 187)))
                    g.FillRectangle(bBlue, 0, 0, header.Width / 2, 3);
                using (SolidBrush bYellow = new SolidBrush(Color.FromArgb(255, 213, 0)))
                    g.FillRectangle(bYellow, header.Width / 2, 0, header.Width - header.Width / 2, 3);
                // Bottom gold divider
                using (Pen pGold = new Pen(Color.FromArgb(120, 218, 178, 86), 1f))
                    g.DrawLine(pGold, 0, header.Height - 1, header.Width, header.Height - 1);
            };
            Controls.Add(header);

            Label lblTitle = new Label();
            lblTitle.Text = "WIZARDRY 8 — УКРАЇНІЗАТОР";
            lblTitle.Font = new Font("Georgia", 15.5f, FontStyle.Bold);
            lblTitle.ForeColor = GoldBright;
            lblTitle.BackColor = Color.Transparent;
            lblTitle.Location = new Point(22, 18);
            lblTitle.AutoSize = true;
            header.Controls.Add(lblTitle);

            Label lblSub = new Label();
            lblSub.Text = "v1.1 • 100% переклад (16 781 запис, ~132 тис. слів) • 30 шрифтів • UI-графіка • 165 НІП";
            lblSub.Font = new Font("Segoe UI", 8.8f, FontStyle.Regular);
            lblSub.ForeColor = TextMuted;
            lblSub.BackColor = Color.Transparent;
            lblSub.Location = new Point(24, 54);
            lblSub.AutoSize = true;
            header.Controls.Add(lblSub);

            // Path selection card
            Panel pathCard = CreateCard(22, 108, 596, 94);
            Controls.Add(pathCard);

            Label lblPathCap = new Label();
            lblPathCap.Text = "Тека встановлення Wizardry 8 (Steam або GOG v1.2.4):";
            lblPathCap.ForeColor = TextPrimary;
            lblPathCap.Location = new Point(14, 12);
            lblPathCap.AutoSize = true;
            pathCard.Controls.Add(lblPathCap);

            _txtPath = new TextBox();
            _txtPath.Location = new Point(14, 36);
            _txtPath.Size = new Size(466, 26);
            _txtPath.BackColor = Color.FromArgb(14, 16, 22);
            _txtPath.ForeColor = TextPrimary;
            _txtPath.BorderStyle = BorderStyle.FixedSingle;
            _txtPath.Font = new Font("Segoe UI", 9.5f);
            _txtPath.TextChanged += delegate { RefreshState(); };
            pathCard.Controls.Add(_txtPath);

            _btnBrowse = CreateFlatButton("Огляд...", Color.FromArgb(46, 52, 68), TextPrimary);
            _btnBrowse.Location = new Point(488, 35);
            _btnBrowse.Size = new Size(94, 28);
            _btnBrowse.Click += OnBrowseClick;
            pathCard.Controls.Add(_btnBrowse);

            _lblStatus = new Label();
            _lblStatus.Location = new Point(14, 68);
            _lblStatus.Size = new Size(568, 20);
            _lblStatus.Font = new Font("Segoe UI", 9f, FontStyle.Bold);
            pathCard.Controls.Add(_lblStatus);

            // Info tip box
            Panel tipCard = CreateCard(22, 212, 596, 62);
            Controls.Add(tipCard);

            Label lblTip = new Label();
            lblTip.Text =
                "Локалізація встановлюється як окремий патч Patches\\PATCH.002 + патч кодування Wiz8.exe.\r\n" +
                "Оригінальні DATA.SLF і PATCH.001 не змінюються, а Wiz8.exe зберігається в _ukrainizer_backup.";
            lblTip.ForeColor = TextMuted;
            lblTip.Font = new Font("Segoe UI", 8.8f);
            lblTip.Location = new Point(14, 10);
            lblTip.Size = new Size(568, 44);
            tipCard.Controls.Add(lblTip);

            // Progress bar
            _progress = new ProgressBar();
            _progress.Location = new Point(22, 286);
            _progress.Size = new Size(596, 18);
            _progress.Minimum = 0;
            _progress.Maximum = 100;
            _progress.Style = ProgressBarStyle.Continuous;
            Controls.Add(_progress);

            // Log output
            _txtLog = new TextBox();
            _txtLog.Location = new Point(22, 314);
            _txtLog.Size = new Size(596, 134);
            _txtLog.Multiline = true;
            _txtLog.ReadOnly = true;
            _txtLog.ScrollBars = ScrollBars.Vertical;
            _txtLog.BackColor = Color.FromArgb(12, 14, 19);
            _txtLog.ForeColor = Color.FromArgb(208, 212, 224);
            _txtLog.BorderStyle = BorderStyle.FixedSingle;
            _txtLog.Font = new Font("Consolas", 8.8f);
            Controls.Add(_txtLog);

            // Bottom buttons
            _btnInstall = CreateFlatButton("Встановити українізатор", GoldAccent, Color.FromArgb(18, 16, 14));
            _btnInstall.Font = new Font("Segoe UI", 10f, FontStyle.Bold);
            _btnInstall.Location = new Point(22, 462);
            _btnInstall.Size = new Size(256, 40);
            _btnInstall.Click += OnInstallClick;
            Controls.Add(_btnInstall);

            _btnRestore = CreateFlatButton("Відновити оригінал", CrimsonAccent, TextPrimary);
            _btnRestore.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _btnRestore.Location = new Point(290, 462);
            _btnRestore.Size = new Size(204, 40);
            _btnRestore.Click += OnRestoreClick;
            Controls.Add(_btnRestore);

            _btnClose = CreateFlatButton("Закрити", Color.FromArgb(42, 46, 58), TextPrimary);
            _btnClose.Location = new Point(506, 462);
            _btnClose.Size = new Size(112, 40);
            _btnClose.Click += delegate { Close(); };
            Controls.Add(_btnClose);
        }

        private Panel CreateCard(int x, int y, int w, int h)
        {
            Panel p = new Panel();
            p.Location = new Point(x, y);
            p.Size = new Size(w, h);
            p.BackColor = BgCard;
            p.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen pen = new Pen(BorderSubtle, 1f))
                    e.Graphics.DrawRectangle(pen, 0, 0, p.Width - 1, p.Height - 1);
            };
            return p;
        }

        private Button CreateFlatButton(string text, Color bg, Color fg)
        {
            Button b = new Button();
            b.Text = text;
            b.BackColor = bg;
            b.ForeColor = fg;
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderSize = 0;
            b.Cursor = Cursors.Hand;
            return b;
        }

        private void OnBrowseClick(object sender, EventArgs e)
        {
            using (FolderBrowserDialog dlg = new FolderBrowserDialog())
            {
                dlg.Description = "Оберіть кореневу теку Wizardry 8 (де лежить Wiz8.exe)";
                if (Directory.Exists(_txtPath.Text))
                    dlg.SelectedPath = _txtPath.Text;
                if (dlg.ShowDialog(this) == DialogResult.OK)
                    _txtPath.Text = dlg.SelectedPath;
            }
        }

        private void RefreshState()
        {
            if (_busy) return;
            string dir = _txtPath.Text.Trim();
            InstallState st = PatchEngine.GetInstallState(dir);
            switch (st)
            {
                case InstallState.InvalidDirectory:
                    _lblStatus.Text = "● Теку гри не знайдено (оберіть теку з Wiz8.exe та Data\\DATA.SLF)";
                    _lblStatus.ForeColor = StatusRed;
                    _btnInstall.Enabled = false;
                    _btnInstall.Text = "Встановити українізатор";
                    _btnRestore.Enabled = false;
                    break;
                case InstallState.NotInstalled:
                    _lblStatus.Text = "● Оригінальна гра готова до встановлення українізатора";
                    _lblStatus.ForeColor = StatusAmber;
                    _btnInstall.Enabled = true;
                    _btnInstall.Text = "Встановити українізатор";
                    _btnRestore.Enabled = false;
                    break;
                case InstallState.Incomplete:
                    _lblStatus.Text = "● Українізатор встановлено не повністю (натисніть «Встановити українізатор»)";
                    _lblStatus.ForeColor = StatusAmber;
                    _btnInstall.Enabled = true;
                    _btnInstall.Text = "Встановити українізатор";
                    _btnRestore.Enabled = true;
                    break;
                case InstallState.InstalledWithBackup:
                    bool current = PatchEngine.IsCurrentVersion(dir);
                    _lblStatus.Text = current
                        ? "● Українізатор уже встановлено (оригінал Wiz8.exe можна відновити)"
                        : "● Встановлено іншу версію українізатора (натисніть «Оновити»)";
                    _lblStatus.ForeColor = current ? StatusGreen : StatusAmber;
                    _btnInstall.Enabled = true;
                    _btnInstall.Text = "Оновити / Перевстановити";
                    _btnRestore.Enabled = true;
                    break;
                case InstallState.InstalledWithoutBackup:
                    _lblStatus.Text = "● Wiz8.exe змінено, оригінал не знайдено (перевірте файли гри у Steam/GOG)";
                    _lblStatus.ForeColor = StatusRed;
                    _btnInstall.Enabled = false;
                    _btnInstall.Text = "Встановити українізатор";
                    _btnRestore.Enabled = false;
                    break;
            }
        }

        private void SetBusy(bool busy)
        {
            _busy = busy;
            _txtPath.Enabled = !busy;
            _btnBrowse.Enabled = !busy;
            _btnInstall.Enabled = !busy;
            _btnRestore.Enabled = !busy;
            _btnClose.Enabled = !busy;
        }

        private void AppendLog(string line)
        {
            if (InvokeRequired)
            {
                BeginInvoke(new Action<string>(AppendLog), line);
                return;
            }
            if (_txtLog.TextLength > 0)
                _txtLog.AppendText("\r\n");
            _txtLog.AppendText(line);
        }

        private void ReportProgress(int pct, string msg)
        {
            if (InvokeRequired)
            {
                BeginInvoke(new Action<int, string>(ReportProgress), pct, msg);
                return;
            }
            if (pct >= 0 && pct <= 100) _progress.Value = pct;
            if (!string.IsNullOrEmpty(msg)) AppendLog(msg);
        }

        private void OnInstallClick(object sender, EventArgs e)
        {
            string dir = _txtPath.Text.Trim();
            SetBusy(true);
            _progress.Value = 0;
            _txtLog.Clear();
            AppendLog("Початок встановлення в: " + dir);

            Thread t = new Thread(delegate()
            {
                try
                {
                    PatchEngine.Install(dir, ReportProgress);
                    BeginInvoke(new Action(delegate()
                    {
                        SetBusy(false);
                        RefreshState();
                        MessageBox.Show(this,
                            "Українізатор Wizardry 8 успішно встановлено!\r\n\r\n" +
                            "Можете одразу запускати гру — українська мова вже активна.\r\n" +
                            "Попередні збереження повністю сумісні.\r\n\r\n" +
                            "Приємної гри!",
                            "Встановлення завершено",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Information);
                    }));
                }
                catch (Exception ex)
                {
                    BeginInvoke(new Action(delegate()
                    {
                        AppendLog("[ПОМИЛКА] " + ex.Message);
                        SetBusy(false);
                        RefreshState();
                        MessageBox.Show(this,
                            "Не вдалося встановити українізатор:\r\n\r\n" + ex.Message,
                            "Помилка встановлення",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error);
                    }));
                }
            });
            t.IsBackground = true;
            t.Start();
        }

        private void OnRestoreClick(object sender, EventArgs e)
        {
            DialogResult dr = MessageBox.Show(this,
                "Відновити оригінальну англійську версію Wizardry 8 та видалити українізатор?",
                "Підтвердження відновлення",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Question);
            if (dr != DialogResult.Yes) return;

            string dir = _txtPath.Text.Trim();
            SetBusy(true);
            _progress.Value = 0;
            _txtLog.Clear();
            AppendLog("Початок відновлення оригіналів у: " + dir);

            Thread t = new Thread(delegate()
            {
                try
                {
                    PatchEngine.Restore(dir, ReportProgress);
                    BeginInvoke(new Action(delegate()
                    {
                        SetBusy(false);
                        RefreshState();
                        MessageBox.Show(this,
                            "Оригінальні файли Wizardry 8 повністю відновлено.",
                            "Відновлення завершено",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Information);
                    }));
                }
                catch (Exception ex)
                {
                    BeginInvoke(new Action(delegate()
                    {
                        AppendLog("[ПОМИЛКА] " + ex.Message);
                        SetBusy(false);
                        RefreshState();
                        MessageBox.Show(this,
                            "Не вдалося відновити оригінали:\r\n\r\n" + ex.Message,
                            "Помилка відновлення",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error);
                    }));
                }
            });
            t.IsBackground = true;
            t.Start();
        }
    }

    // =========================================================================
    // Entry Point: Dual GUI + Silent CLI (LBK Launcher / Steam Deck Friendly)
    // =========================================================================

    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [DllImport("kernel32.dll")]
        private static extern bool AttachConsole(int dwProcessId);

        [STAThread]
        private static int Main(string[] args)
        {
            if (args != null && args.Length > 0)
                return RunCli(args);

            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
            return 0;
        }

        private static int RunCli(string[] args)
        {
            AttachConsole(-1);
            try { Console.OutputEncoding = Encoding.UTF8; } catch { }

            string mode = "";
            string gameDir = "";
            bool silent = false;

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                string low = a.ToLowerInvariant();
                if (low == "--install" || low == "-i" || low == "/install")
                {
                    mode = "install";
                }
                else if (low == "--restore" || low == "--uninstall" || low == "-r" || low == "/uninstall")
                {
                    mode = "restore";
                }
                else if (low == "--status" || low == "-s")
                {
                    mode = "status";
                }
                else if (low == "--silent" || low == "/s" || low == "/verysilent" || low == "/quiet")
                {
                    silent = true;
                }
                else if (low.StartsWith("/d=") || low.StartsWith("--dir="))
                {
                    gameDir = a.Substring(a.IndexOf('=') + 1).Trim('"');
                }
                else if (low == "--help" || low == "-h" || low == "/?")
                {
                    PrintUsage();
                    return 0;
                }
                else if (!a.StartsWith("-") && !a.StartsWith("/") && string.IsNullOrEmpty(gameDir))
                {
                    gameDir = a.Trim('"');
                }
            }

            if (string.IsNullOrEmpty(mode) && silent)
                mode = "install";

            if (string.IsNullOrEmpty(mode))
            {
                PrintUsage();
                return 1;
            }

            if (string.IsNullOrEmpty(gameDir))
                gameDir = PatchEngine.AutoDetectGameDirectory();

            Action<int, string> reporter = delegate(int pct, string msg)
            {
                if (!string.IsNullOrEmpty(msg))
                    Console.WriteLine(string.Format("[{0,3}%] {1}", pct, msg));
            };

            try
            {
                if (mode == "status")
                {
                    InstallState st = PatchEngine.GetInstallState(gameDir);
                    Console.WriteLine("GameDir: " + gameDir);
                    Console.WriteLine("State  : " + st.ToString());
                    Console.WriteLine("Current: " + PatchEngine.IsCurrentVersion(gameDir));
                    return (st == InstallState.InvalidDirectory) ? 2 : 0;
                }
                else if (mode == "install")
                {
                    PatchEngine.Install(gameDir, reporter);
                    return 0;
                }
                else if (mode == "restore")
                {
                    PatchEngine.Restore(gameDir, reporter);
                    return 0;
                }
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("[ERROR] " + ex.Message);
                return 1;
            }
            return 0;
        }

        private static void PrintUsage()
        {
            Console.WriteLine("Wizardry 8 — Українізатор v1.1");
            Console.WriteLine("Використання:");
            Console.WriteLine("  Wizardry8_UK_Installer_v1.1.exe                                    — графічний режим (GUI)");
            Console.WriteLine("  Wizardry8_UK_Installer_v1.1.exe --install \"<шлях_до_Wizardry8>\"    — встановити з CLI");
            Console.WriteLine("  Wizardry8_UK_Installer_v1.1.exe --restore \"<шлях_до_Wizardry8>\"    — відновити оригінал");
            Console.WriteLine("  Wizardry8_UK_Installer_v1.1.exe --status  \"<шлях_до_Wizardry8>\"    — перевірити стан");
            Console.WriteLine("  Wizardry8_UK_Installer_v1.1.exe /S /D=\"<шлях_до_Wizardry8>\"        — тихе встановлення (для лаунчерів)");
        }
    }
}
