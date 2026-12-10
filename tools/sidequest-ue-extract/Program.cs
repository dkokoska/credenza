using System.Text.RegularExpressions;
using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.Core.Misc;
using CUE4Parse.UE4.Versions;
using CUE4Parse_Conversion.Options;
using CUE4Parse_Conversion.Textures;
using Newtonsoft.Json;
using SkiaSharp;

namespace SidequestUeExtract;

internal static class Program
{
    private static int Main(string[] args)
    {
        if (args.Length == 0)
        {
            PrintUsage();
            return 1;
        }

        string cmd = args[0].ToLowerInvariant();
        var opts = ParseArgs(args.Skip(1).ToArray());

        try
        {
            return cmd switch
            {
                "gen-usmap" => RunGenUsmap(opts),
                "scan" => RunScan(opts),
                "probe" => RunProbe(opts),
                "export-texture" => RunExportTexture(opts),
                "export-textures-batch" => RunExportTexturesBatch(opts),
                "export-json" => RunExportJson(opts),
                "export-raw" => RunExportRaw(opts),
                _ => UnknownCommand(cmd),
            };
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"[FATAL] {ex.GetType().Name}: {ex.Message}");
            if (ex.InnerException != null)
            {
                Console.Error.WriteLine($"[INNER] {ex.InnerException.GetType().Name}: {ex.InnerException.Message}");
            }
            return 2;
        }
    }

    private static int UnknownCommand(string cmd)
    {
        Console.Error.WriteLine($"Unknown command: {cmd}");
        PrintUsage();
        return 1;
    }

    private static void PrintUsage()
    {
        Console.WriteLine("Sidequest UE4/UE5 Headless Extractor (CUE4Parse)");
        Console.WriteLine("Usage:");
        Console.WriteLine("  SidequestUeExtract gen-usmap --exe <Shipping.exe> --out <mappings.usmap>");
        Console.WriteLine("  SidequestUeExtract scan --paks <dir> [--ue GAME_UE5_6] [--aes <hex>] [--usmap <file>] [--pattern <regex>] [--limit 100]");
        Console.WriteLine("  SidequestUeExtract probe --paks <dir> --asset <packagePath> [--ue GAME_UE5_6] [--aes <hex>] [--usmap <file>]");
        Console.WriteLine("  SidequestUeExtract export-texture --paks <dir> --asset <packagePath> --out <file.png> [--ue GAME_UE5_6] [--aes <hex>] [--usmap <file>]");
        Console.WriteLine("  SidequestUeExtract export-json --paks <dir> --pattern <regex> --out <merged.json> [--ue GAME_UE5_6] [--aes <hex>] [--usmap <file>] [--limit 500] [--skip-errors] [--include-path]");
    }

    private static Dictionary<string, string> ParseArgs(string[] args)
    {
        var dict = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i];
            if (!a.StartsWith("--")) continue;
            string key = a.Substring(2);
            if (i + 1 < args.Length && !args[i + 1].StartsWith("--"))
            {
                dict[key] = args[++i];
            }
            else
            {
                dict[key] = "true";
            }
        }
        return dict;
    }

    private static string RequireOpt(Dictionary<string, string> opts, string key)
    {
        if (!opts.TryGetValue(key, out string? val) || string.IsNullOrWhiteSpace(val))
        {
            throw new ArgumentException($"Missing required option --{key}");
        }
        return val.Trim();
    }

    private static EGame ParseUeVersion(Dictionary<string, string> opts)
    {
        if (!opts.TryGetValue("ue", out string? val) || string.IsNullOrWhiteSpace(val))
        {
            return EGame.GAME_UE5_6;
        }
        if (Enum.TryParse<EGame>(val.Trim(), ignoreCase: true, out var parsed))
        {
            return parsed;
        }
        throw new ArgumentException($"Invalid --ue enum value '{val}' (example: GAME_UE5_3, GAME_UE5_4, GAME_UE5_5, GAME_UE5_6)");
    }

    private static int RunGenUsmap(Dictionary<string, string> opts)
    {
        string exePath = RequireOpt(opts, "exe");
        string outPath = RequireOpt(opts, "out");
        if (!File.Exists(exePath))
        {
            throw new FileNotFoundException($"Game executable not found: {exePath}");
        }
        string? outDir = Path.GetDirectoryName(Path.GetFullPath(outPath));
        if (!string.IsNullOrEmpty(outDir))
        {
            Directory.CreateDirectory(outDir);
        }

        Console.WriteLine($"[GEN-USMAP] Inspecting {exePath}...");
        bool ok = UsmapGenerator.Generate(exePath, outPath, EUsmapCompressionMethod.None);
        if (!ok || !File.Exists(outPath))
        {
            throw new InvalidOperationException("UsmapGenerator.Generate failed to create mapping file.");
        }
        Console.WriteLine($"[GEN-USMAP] Created {outPath} ({new FileInfo(outPath).Length} bytes)");
        return 0;
    }

    private static DefaultFileProvider OpenProvider(Dictionary<string, string> opts)
    {
        string paksDir = RequireOpt(opts, "paks");
        if (!Directory.Exists(paksDir))
        {
            throw new DirectoryNotFoundException($"Paks directory not found: {paksDir}");
        }

        string exeDir = AppContext.BaseDirectory;
        string oodlePath = Path.Combine(exeDir, "oo2core_9_win64.dll");
        if (!File.Exists(oodlePath))
        {
            OodleHelper.DownloadOodleDll(ref oodlePath);
        }
        if (File.Exists(oodlePath))
        {
            OodleHelper.Initialize(oodlePath);
        }

        string zlibPath = Path.Combine(exeDir, "zlib-ng2.dll");
        if (!File.Exists(zlibPath))
        {
            ZlibHelper.DownloadDll(zlibPath);
        }
        if (File.Exists(zlibPath))
        {
            ZlibHelper.Initialize(zlibPath);
        }

        EGame ueVer = ParseUeVersion(opts);
        var provider = new DefaultFileProvider(paksDir, SearchOption.AllDirectories, new VersionContainer(ueVer), StringComparer.OrdinalIgnoreCase);
        provider.Initialize();

        string aesHex = opts.TryGetValue("aes", out var a) && !string.IsNullOrWhiteSpace(a)
            ? a.Trim()
            : "0x0000000000000000000000000000000000000000000000000000000000000000";
        provider.SubmitKey(new FGuid(), new FAesKey(aesHex));
        provider.Mount();

        if (opts.TryGetValue("usmap", out string? usmapPath) && !string.IsNullOrWhiteSpace(usmapPath))
        {
            if (!File.Exists(usmapPath))
            {
                throw new FileNotFoundException($"USMAP file not found: {usmapPath}");
            }
            provider.MappingsContainer = new FileUsmapTypeMappingsProvider(usmapPath);
            Console.WriteLine($"[INFO] Loaded USMAP mappings: {usmapPath}");
        }

        Console.WriteLine($"[INFO] Mounted {provider.Files.Count} files ({ueVer})");
        return provider;
    }

    private static int RunScan(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        Regex? rx = opts.TryGetValue("pattern", out var pat) && !string.IsNullOrWhiteSpace(pat)
            ? new Regex(pat, RegexOptions.IgnoreCase)
            : null;
        int limit = opts.TryGetValue("limit", out var limStr) && int.TryParse(limStr, out int l) ? l : 100;

        var matches = provider.Files.Keys
            .Where(k => rx == null || rx.IsMatch(k))
            .OrderBy(k => k, StringComparer.OrdinalIgnoreCase)
            .ToList();

        Console.WriteLine($"[SCAN] Total matching files: {matches.Count}");
        foreach (string path in matches.Take(limit))
        {
            Console.WriteLine(path);
        }
        return 0;
    }

    private static string ResolveAssetPath(DefaultFileProvider provider, string assetOpt)
    {
        string norm = assetOpt.Replace('\\', '/').TrimStart('/');
        if (provider.Files.ContainsKey(norm)) return norm;

        foreach (string ext in new[] { ".uasset", ".umap" })
        {
            if (provider.Files.ContainsKey(norm + ext)) return norm + ext;
        }

        string? hit = provider.Files.Keys.FirstOrDefault(k =>
            k.EndsWith(norm, StringComparison.OrdinalIgnoreCase) ||
            k.EndsWith(norm + ".uasset", StringComparison.OrdinalIgnoreCase) ||
            k.EndsWith(norm + ".umap", StringComparison.OrdinalIgnoreCase));
        if (hit != null) return hit;

        throw new FileNotFoundException($"Package not found in mounted archives: {assetOpt}");
    }

    private static int RunProbe(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        string assetArg = RequireOpt(opts, "asset");
        string pkgPath = ResolveAssetPath(provider, assetArg);
        Console.WriteLine($"[PROBE] Loading package: {pkgPath}");

        var pkg = provider.LoadPackage(pkgPath);
        var exports = pkg.GetExports().ToList();
        Console.WriteLine($"[PROBE] Export count: {exports.Count}");
        foreach (var exp in exports.Take(20))
        {
            Console.WriteLine($"  - {exp.Name} ({exp.ExportType})");
        }

        string json = JsonConvert.SerializeObject(exports, Formatting.Indented);
        Console.WriteLine("[PROBE JSON PREVIEW]");
        Console.WriteLine(json.Length > 1400 ? json.Substring(0, 1400) + "\n...<truncated>" : json);
        return 0;
    }

    private static int RunExportTexture(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        string assetArg = RequireOpt(opts, "asset");
        string outPath = RequireOpt(opts, "out");
        string pkgPath = ResolveAssetPath(provider, assetArg);

        var pkg = provider.LoadPackage(pkgPath);
        var tex = pkg.GetExports().OfType<UTexture2D>().FirstOrDefault();
        if (tex == null)
        {
            throw new InvalidOperationException($"No UTexture2D export found inside {pkgPath}");
        }

        var fullOutDir = Path.GetDirectoryName(Path.GetFullPath(outPath));
        if (!string.IsNullOrEmpty(fullOutDir))
        {
            Directory.CreateDirectory(fullOutDir);
        }

        var options = new ExportOptions();
        var decoded = TextureDecoder.Decode(tex, options);
        if (decoded == null)
        {
            throw new InvalidOperationException($"Texture decode returned null for {pkgPath}");
        }

        byte[] encoded = TextureEncoder.Encode(decoded, options, out string ext);
        if (encoded == null || encoded.Length == 0)
        {
            throw new InvalidOperationException("Failed to encode decoded texture to PNG.");
        }

        File.WriteAllBytes(outPath, encoded);
        Console.WriteLine($"[TEXTURE] Saved {outPath} ({decoded.Width}x{decoded.Height}, format={ext}, {encoded.Length} bytes)");
        return 0;
    }

    private static int RunExportTexturesBatch(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        string listPath = RequireOpt(opts, "list");
        string outDir = RequireOpt(opts, "out-dir");
        int size = opts.TryGetValue("size", out var szStr) && int.TryParse(szStr, out int s) ? Math.Clamp(s, 32, 512) : 96;
        bool skipErrors = opts.ContainsKey("skip-errors");

        if (!File.Exists(listPath))
        {
            throw new FileNotFoundException($"Texture manifest JSON not found: {listPath}");
        }

        var map = JsonConvert.DeserializeObject<Dictionary<string, string>>(File.ReadAllText(listPath))
                  ?? new Dictionary<string, string>();
        Directory.CreateDirectory(outDir);

        int ok = 0;
        int failed = 0;
        var exportOpts = new ExportOptions();

        foreach (var kv in map)
        {
            string filename = Path.GetFileName(kv.Key);
            string assetPath = kv.Value;
            if (string.IsNullOrWhiteSpace(filename) || string.IsNullOrWhiteSpace(assetPath))
            {
                continue;
            }
            string dest = Path.Combine(outDir, filename);
            if (File.Exists(dest) && new FileInfo(dest).Length > 0)
            {
                ok++;
                continue;
            }
            try
            {
                string pkgPath = ResolveAssetPath(provider, assetPath);
                var pkg = provider.LoadPackage(pkgPath);
                var tex = pkg.GetExports().OfType<UTexture2D>().FirstOrDefault();
                if (tex == null)
                {
                    failed++;
                    continue;
                }
                var decoded = TextureDecoder.Decode(tex, exportOpts);
                if (decoded == null)
                {
                    failed++;
                    continue;
                }
                byte[] encoded = TextureEncoder.Encode(decoded, exportOpts, out _);
                if (encoded == null || encoded.Length == 0)
                {
                    failed++;
                    continue;
                }
                using var srcBmp = SKBitmap.Decode(encoded);
                if (srcBmp == null)
                {
                    failed++;
                    continue;
                }
                using var resized = srcBmp.Resize(new SKImageInfo(size, size), SKFilterQuality.Medium);
                using var target = resized ?? srcBmp;
                using var img = SKImage.FromBitmap(target);
                using var webp = img.Encode(SKEncodedImageFormat.Webp, 82);
                File.WriteAllBytes(dest, webp.ToArray());
                ok++;
            }
            catch (Exception ex)
            {
                failed++;
                if (!skipErrors) throw;
                if (failed <= 5)
                {
                    Console.WriteLine($"[BATCH-WARN] {kv.Key}: {ex.Message}");
                }
            }
        }

        Console.WriteLine($"[BATCH-TEXTURE] Exported: {ok}, Failed: {failed} -> {outDir}");
        return 0;
    }

    private static int RunExportJson(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        string pattern = RequireOpt(opts, "pattern");
        string outPath = RequireOpt(opts, "out");
        int limit = opts.TryGetValue("limit", out var limStr) && int.TryParse(limStr, out int l) ? l : 500;
        bool skipErrors = opts.ContainsKey("skip-errors");
        bool includePath = opts.ContainsKey("include-path");

        var rx = new Regex(pattern, RegexOptions.IgnoreCase);
        var targets = provider.Files.Keys
            .Where(k => (k.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) || k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase)) && rx.IsMatch(k))
            .OrderBy(k => k, StringComparer.OrdinalIgnoreCase)
            .Take(limit)
            .ToList();

        Console.WriteLine($"[EXPORT-JSON] Matched {targets.Count} packages");
        var allExports = new List<object>();
        int ok = 0;
        int errCount = 0;
        var distinctErrors = new HashSet<string>();

        foreach (string path in targets)
        {
            try
            {
                var pkg = provider.LoadPackage(path);
                if (includePath)
                {
                    allExports.Add(new { PackagePath = path, Exports = pkg.GetExports().ToList() });
                }
                else
                {
                    foreach (var exp in pkg.GetExports())
                    {
                        allExports.Add(exp);
                    }
                }
                ok++;
            }
            catch (Exception ex)
            {
                errCount++;
                distinctErrors.Add($"{ex.GetType().Name}: {ex.Message}");
                if (!skipErrors) throw;
            }
        }

        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outPath))!);
        string json = JsonConvert.SerializeObject(allExports, Formatting.Indented);
        File.WriteAllText(outPath, json);

        Console.WriteLine($"[EXPORT-JSON] Succeeded: {ok}, Failed: {errCount}, Total exports: {allExports.Count} -> {outPath}");
        foreach (string err in distinctErrors.Take(5))
        {
            Console.WriteLine($"  [ERR SAMPLE] {err}");
        }
        return 0;
    }

    private static int RunExportRaw(Dictionary<string, string> opts)
    {
        using var provider = OpenProvider(opts);
        string assetArg = RequireOpt(opts, "asset").Replace('\\', '/').TrimStart('/');
        string outPath = RequireOpt(opts, "out");
        string? hit = provider.Files.Keys.FirstOrDefault(k =>
            k.Equals(assetArg, StringComparison.OrdinalIgnoreCase) ||
            k.EndsWith(assetArg, StringComparison.OrdinalIgnoreCase));
        if (hit == null)
        {
            throw new FileNotFoundException($"File not found in mounted archives: {assetArg}");
        }
        byte[] data = provider.SaveAsset(hit);
        string? dir = Path.GetDirectoryName(Path.GetFullPath(outPath));
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        File.WriteAllBytes(outPath, data);
        Console.WriteLine($"[RAW] Saved {hit} -> {outPath} ({data.Length} bytes)");
        return 0;
    }
}
