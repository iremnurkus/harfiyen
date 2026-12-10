using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace Harfiyen.Api.Services;

/// <summary>
/// Supabase'in REST (PostgREST) arayüzü için küçük istemci.
/// Ayarlar: Supabase:Url ve Supabase:SecretKey
/// (ortam değişkeni olarak Supabase__Url / Supabase__SecretKey ya da SUPABASE_URL / SUPABASE_SECRET_KEY).
/// Ayar yoksa IsEnabled false olur ve API yerel dosyalarla / bellekte çalışmaya devam eder.
/// </summary>
public sealed class SupabaseRest
{
    private const int PageSize = 1000;

    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);

    private readonly HttpClient? _http;

    public bool IsEnabled => _http is not null;

    public SupabaseRest(IConfiguration configuration, ILogger<SupabaseRest> logger)
    {
        var url = FirstNonEmpty(configuration["Supabase:Url"], configuration["SUPABASE_URL"]);
        var key = FirstNonEmpty(configuration["Supabase:SecretKey"], configuration["SUPABASE_SECRET_KEY"]);

        if (url is null || key is null)
        {
            logger.LogWarning(
                "Supabase ayarlı değil (Supabase:Url / Supabase:SecretKey). Soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.");
            return;
        }

        if (url.StartsWith("sb_", StringComparison.Ordinal) || url.StartsWith("eyJ", StringComparison.Ordinal))
        {
            logger.LogError(
                "Supabase:Url alanına bir API anahtarı girilmiş gibi görünüyor. Url https://<proje-ref>.supabase.co, " +
                "SecretKey sb_secret_... olmalı. Supabase kapalı: soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.");
            return;
        }

        var baseUri = NormalizeBaseUrl(url);
        if (baseUri is null)
        {
            logger.LogError(
                "Supabase:Url geçersiz ({Length} karakter, '{Preview}...'). https://<proje-ref>.supabase.co biçiminde olmalı. " +
                "Supabase kapalı: soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.",
                url.Length,
                url.Length > 12 ? url[..12] : url);
            return;
        }

        var handler = new SocketsHttpHandler { PooledConnectionLifetime = TimeSpan.FromMinutes(5) };
        _http = new HttpClient(handler)
        {
            BaseAddress = new Uri(baseUri, "rest/v1/"),
            Timeout = TimeSpan.FromSeconds(15)
        };
        logger.LogInformation("Supabase etkin: {Host}", baseUri.Host);
        // Yeni Supabase anahtarları (sb_secret_...) JWT değildir; yalnızca apikey başlığında gönderilir.
        _http.DefaultRequestHeaders.Add("apikey", key);
        _http.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
    }

    /// <summary>Sorgunun tüm satırlarını sayfa sayfa okur. Örnek: "harfiyen_sorular?select=*&amp;durum=eq.onaylandi&amp;order=id"</summary>
    public async Task<List<T>> SelectAllAsync<T>(string pathAndQuery, CancellationToken ct = default)
    {
        var http = Require();
        var all = new List<T>();
        var separator = pathAndQuery.Contains('?') ? '&' : '?';

        for (var offset = 0; ; offset += PageSize)
        {
            using var response = await http.GetAsync(
                $"{pathAndQuery}{separator}limit={PageSize}&offset={offset}", ct);
            await EnsureSuccessAsync(response, ct);
            var page = await response.Content.ReadFromJsonAsync<List<T>>(JsonOptions, ct) ?? [];
            all.AddRange(page);
            if (page.Count < PageSize)
                return all;
        }
    }

    /// <summary>Satır(lar)ı ekler; aynı anahtar varsa günceller.</summary>
    public async Task UpsertAsync(string table, object rows, string onConflict, CancellationToken ct = default)
    {
        var http = Require();
        using var request = new HttpRequestMessage(HttpMethod.Post, $"{table}?on_conflict={onConflict}")
        {
            Content = new StringContent(JsonSerializer.Serialize(rows, JsonOptions), Encoding.UTF8, "application/json")
        };
        request.Headers.Add("Prefer", "resolution=merge-duplicates,return=minimal");
        using var response = await http.SendAsync(request, ct);
        await EnsureSuccessAsync(response, ct);
    }

    /// <summary>Filtreye uyan satırları siler. Örnek: "harfiyen_odalar?kod=eq.ABC123"</summary>
    public async Task DeleteAsync(string pathAndFilter, CancellationToken ct = default)
    {
        var http = Require();
        using var response = await http.DeleteAsync(pathAndFilter, ct);
        await EnsureSuccessAsync(response, ct);
    }

    private HttpClient Require() =>
        _http ?? throw new InvalidOperationException("Supabase ayarlı değil.");

    private static async Task EnsureSuccessAsync(HttpResponseMessage response, CancellationToken ct)
    {
        if (response.IsSuccessStatusCode) return;
        var body = await response.Content.ReadAsStringAsync(ct);
        throw new HttpRequestException(
            $"Supabase isteği başarısız: {(int)response.StatusCode} {response.ReasonPhrase}: {body}",
            null,
            response.StatusCode);
    }

    private static string? FirstNonEmpty(params string?[] values) =>
        values
            .Select(v => v?.Trim().Trim('"', '\'').Trim())
            .FirstOrDefault(v => !string.IsNullOrEmpty(v));

    /// <summary>
    /// Elle girilen adresi düzeltir: boşluk/tırnak, eksik https://, sondaki /rest/v1 ve yalnızca proje ref'i
    /// ("abcd1234") girilmesi durumlarını kabul eder. Geçerli değilse null döner.
    /// </summary>
    private static Uri? NormalizeBaseUrl(string raw)
    {
        var value = raw.Trim().Trim('"', '\'').Trim();
        if (value.Length == 0 || value.Any(char.IsWhiteSpace))
            return null;

        if (!value.Contains("://", StringComparison.Ordinal))
        {
            value = value.Contains('.') ? "https://" + value : $"https://{value}.supabase.co";
        }

        value = value.TrimEnd('/');
        if (value.EndsWith("/rest/v1", StringComparison.OrdinalIgnoreCase))
            value = value[..^"/rest/v1".Length];

        if (!Uri.TryCreate(value + "/", UriKind.Absolute, out var uri)
            || (uri.Scheme != Uri.UriSchemeHttps && uri.Scheme != Uri.UriSchemeHttp)
            || string.IsNullOrEmpty(uri.Host))
        {
            return null;
        }

        // Panel adresi yapıştırıldıysa (supabase.com/dashboard/project/<ref>) proje adresine çevir
        if (uri.Host.EndsWith("supabase.com", StringComparison.OrdinalIgnoreCase))
        {
            var segments = uri.AbsolutePath.Split('/', StringSplitOptions.RemoveEmptyEntries);
            var index = Array.IndexOf(segments, "project");
            return index >= 0 && index + 1 < segments.Length
                ? new Uri($"https://{segments[index + 1]}.supabase.co/")
                : null;
        }

        return new Uri(uri.GetLeftPart(UriPartial.Authority) + "/");
    }
}
