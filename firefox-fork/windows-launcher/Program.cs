using System.Diagnostics;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;

const string BundleResource = "PrizmBrowser.bundle.zip";

try
{
    var appVersion = Assembly.GetExecutingAssembly().GetName().Version?.ToString(3) ?? "1.0.0";
    using var bundle = Assembly.GetExecutingAssembly().GetManifestResourceStream(BundleResource)
        ?? throw new FileNotFoundException("The embedded Firefox bundle is missing.");
    var bundleId = Convert.ToHexString(SHA256.HashData(bundle)).ToLowerInvariant()[..16];
    var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    var installDirectory = Path.Combine(
        localAppData,
        "Abdelrahman HomeLabs",
        "Prizm Browser",
        $"{appVersion}-{bundleId}"
    );
    var firefoxPath = Path.Combine(installDirectory, "firefox.exe");

    if (!File.Exists(firefoxPath))
    {
        ExtractBundle(installDirectory);
    }

    var profileDirectory = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
        ".prism-browser",
        "prism-gecko-profile"
    );
    PrepareProfile(installDirectory, profileDirectory);

    var startInfo = new ProcessStartInfo
    {
        FileName = firefoxPath,
        WorkingDirectory = installDirectory,
        UseShellExecute = false
    };
    startInfo.ArgumentList.Add("-no-remote");
    startInfo.ArgumentList.Add("-profile");
    startInfo.ArgumentList.Add(profileDirectory);
    foreach (var argument in args)
    {
        startInfo.ArgumentList.Add(argument);
    }

    if (Process.Start(startInfo) is null)
    {
        throw new InvalidOperationException("Windows could not start Firefox.");
    }
    return 0;
}
catch (Exception exception)
{
    NativeMethods.MessageBoxW(
        IntPtr.Zero,
        $"Prizm Browser could not start.\n\n{exception.Message}",
        "Prizm Browser",
        0x10
    );
    return 1;
}

static void ExtractBundle(string installDirectory)
{
    var assembly = Assembly.GetExecutingAssembly();
    using var payload = assembly.GetManifestResourceStream(BundleResource)
        ?? throw new FileNotFoundException("The embedded Firefox bundle is missing.");

    var parentDirectory = Path.GetDirectoryName(installDirectory)
        ?? throw new InvalidOperationException("Could not resolve the application install directory.");
    Directory.CreateDirectory(parentDirectory);

    var stagingDirectory = Path.Combine(parentDirectory, $".extract-{Guid.NewGuid():N}");
    Directory.CreateDirectory(stagingDirectory);
    try
    {
        using var archive = new ZipArchive(payload, ZipArchiveMode.Read);
        var stagingRoot = Path.GetFullPath(stagingDirectory) + Path.DirectorySeparatorChar;
        foreach (var entry in archive.Entries)
        {
            var destination = Path.GetFullPath(Path.Combine(stagingDirectory, entry.FullName));
            if (!destination.StartsWith(stagingRoot, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException($"Unsafe path in embedded bundle: {entry.FullName}");
            }

            if (entry.Name.Length == 0)
            {
                Directory.CreateDirectory(destination);
                continue;
            }

            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            using var source = entry.Open();
            using var target = File.Create(destination);
            source.CopyTo(target);
        }

        if (!File.Exists(Path.Combine(stagingDirectory, "firefox.exe")))
        {
            throw new InvalidDataException("The embedded bundle does not contain firefox.exe.");
        }

        try
        {
            Directory.Move(stagingDirectory, installDirectory);
        }
        catch (IOException) when (File.Exists(Path.Combine(installDirectory, "firefox.exe")))
        {
            // Another launcher instance finished extracting the same version.
        }
    }
    finally
    {
        if (Directory.Exists(stagingDirectory))
        {
            Directory.Delete(stagingDirectory, recursive: true);
        }
    }
}

static void PrepareProfile(string installDirectory, string profileDirectory)
{
    var bundledProfile = Path.Combine(installDirectory, "prism-profile");
    var chromeDirectory = Path.Combine(profileDirectory, "chrome");
    Directory.CreateDirectory(chromeDirectory);
    File.Copy(Path.Combine(bundledProfile, "user.js"), Path.Combine(profileDirectory, "user.js"), overwrite: true);
    File.Copy(
        Path.Combine(bundledProfile, "chrome", "userChrome.css"),
        Path.Combine(chromeDirectory, "userChrome.css"),
        overwrite: true
    );
    File.Copy(
        Path.Combine(bundledProfile, "chrome", "userContent.css"),
        Path.Combine(chromeDirectory, "userContent.css"),
        overwrite: true
    );
}

internal static class NativeMethods
{
    [System.Runtime.InteropServices.DllImport("user32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    internal static extern int MessageBoxW(IntPtr window, string text, string caption, uint type);
}
