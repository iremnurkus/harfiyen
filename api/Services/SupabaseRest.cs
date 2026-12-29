using System.Globalization;
using System.Net;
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

    // Son isteğin sonucu; /health yanıtında gösterilir.
    private sealed record RequestState(bool Ok, int? ErrorCode);
    private volatile RequestState? _lastRequest;
    private readonly bool _misconfigured;

    public bool IsEnabled => _http is not null;

    /// <summary>"bagli" | "hata" | "ayarsiz"</summary>
    public string Status =>
        _misconfigured || _lastRequest is { Ok: false } ? "hata"
        : IsEnabled ? "bagli"
        : "ayarsiz";

    /// <summary>Son istek başarısızsa HTTP durum kodu; başarılıysa ya da yanıt hiç gelmediyse null.</summary>
    public int? LastErrorCode => _lastRequest?.ErrorCode;

    public SupabaseRest(IConfiguration configuration, ILogger<SupabaseRest> logger)
    {
        var url = FirstNonEmpty(configuration["Supabase:Url"], configuration["SUPABASE_URL"]);
        var key = CleanKey(FirstNonEmpty(configuration["Supabase:SecretKey"], configuration["SUPABASE_SECRET_KEY"]));

        if (url is null || key is null)
        {
            logger.LogWarning(
                "Supabase ayarlı değil (Supabase:Url / Supabase:SecretKey). Soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.");
            return;
        }

        if (url.StartsWith("sb_", StringComparison.Ordinal) || url.StartsWith("eyJ", StringComparison.Ordinal))
        {
            _misconfigured = true;
            logger.LogError(
                "Supabase:Url alanına bir API anahtarı girilmiş gibi görünüyor. Url https://<proje-ref>.supabase.co, " +
                "SecretKey sb_secret_... olmalı. Supabase kapalı: soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.");
            return;
        }

        var baseUri = NormalizeBaseUrl(url);
        if (baseUri is null)
        {
            _misconfigured = true;
            logger.LogError(
                "Supabase:Url geçersiz ({Length} karakter, '{Preview}...'). https://<proje-ref>.supabase.co biçiminde olmalı. " +
                "Supabase kapalı: soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.",
                url.Length,
                url.Length > 12 ? url[..12] : url);
            return;
        }

        if (FindKeyProblem(key, baseUri) is { } problem)
        {
            _misconfigured = true;
            logger.LogError(
                "Supabase:SecretKey kullanılamıyor: {Problem} Supabase panelinde Project Settings > API Keys altındaki " +
                "sb_secret_... anahtarı girilmeli. Supabase kapalı: soru havuzu havuz.jsonl'dan okunacak, odalar yalnızca bellekte tutulacak.",
                problem);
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
        // Eski tip service_role anahtarı JWT'dir; Supabase'in REST örneklerindeki gibi Authorization ile de gönderilir.
        if (key.StartsWith("eyJ", StringComparison.Ordinal))
            _http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", key);
        _http.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
    }

    /// <summary>Sorgunun tüm satırlarını sayfa sayfa okur. Örnek: "harfiyen_sorular?select=*&amp;durum=eq.onaylandi&amp;order=id"</summary>
    public async Task<List<T>> SelectAllAsync<T>(string pathAndQuery, CancellationToken ct = default)
    {
        var all = new List<T>();
        var separator = pathAndQuery.Contains('?') ? '&' : '?';

        // Sunucunun sayfa sınırı PageSize'dan küçük olabilir; bu yüzden boş sayfa gelene kadar okunur.
        while (true)
        {
            using var request = new HttpRequestMessage(
                HttpMethod.Get, $"{pathAndQuery}{separator}limit={PageSize}&offset={all.Count}");
            using var response = await SendAsync(request, ct);
            var page = await response.Content.ReadFromJsonAsync<List<T>>(JsonOptions, ct) ?? [];
            if (page.Count == 0)
                return all;
            all.AddRange(page);
        }
    }

    /// <summary>Satır(lar)ı ekler; aynı anahtar varsa günceller.</summary>
    public async Task UpsertAsync(string table, object rows, string onConflict, CancellationToken ct = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, $"{table}?on_conflict={onConflict}")
        {
            Content = new StringContent(JsonSerializer.Serialize(rows, JsonOptions), Encoding.UTF8, "application/json")
        };
        request.Headers.Add("Prefer", "resolution=merge-duplicates,return=minimal");
        using var response = await SendAsync(request, ct);
    }

    /// <summary>Filtreye uyan satırları siler. Örnek: "harfiyen_odalar?kod=eq.ABC123"</summary>
    public async Task DeleteAsync(string pathAndFilter, CancellationToken ct = default)
    {
        using var request = new HttpRequestMessage(HttpMethod.Delete, pathAndFilter);
        using var response = await SendAsync(request, ct);
    }

    /// <summary>
    /// İsteği gönderir, başarısızsa hata fırlatır ve sonucu Status için saklar.
    /// HttpClient zaman aşımı OperationCanceledException'dır; "kapanış" sanılıp arka plan servislerini
    /// durdurmasın diye TimeoutException'a çevrilir.
    /// </summary>
    private async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        HttpResponseMessage? response = null;
        try
        {
            response = await Require().SendAsync(request, ct);
            await EnsureSuccessAsync(response, ct);
            _lastRequest = new RequestState(true, null);
            return response;
        }
        catch (Exception ex) when (!ct.IsCancellationRequested)
        {
            _lastRequest = new RequestState(false, response is null ? null : (int)response.StatusCode);
            response?.Dispose();
            if (ex is OperationCanceledException)
                throw new TimeoutException("Supabase isteği zaman aşımına uğradı.", ex);
            throw;
        }
    }

    private HttpClient Require() =>
        _http ?? throw new InvalidOperationException("Supabase ayarlı değil.");

    private static async Task EnsureSuccessAsync(HttpResponseMessage response, CancellationToken ct)
    {
        if (response.IsSuccessStatusCode) return;
        var body = await response.Content.ReadAsStringAsync(ct);
        if (response.StatusCode == HttpStatusCode.Unauthorized)
            body += " (Supabase:SecretKey bu projenin geçerli bir sb_secret_... anahtarı olmalı.)";
        throw new HttpRequestException(
            $"Supabase isteği başarısız: {(int)response.StatusCode} {response.ReasonPhrase}: {body}",
            null,
            response.StatusCode);
    }

    private static string? FirstNonEmpty(params string?[] values) =>
        values
            .Select(v => v?.Trim().Trim('"', '\'').Trim())
            .FirstOrDefault(v => !string.IsNullOrEmpty(v));

    /// <summary>Yapıştırırken araya karışan boşluk, satır sonu, tırnak ve görünmez karakterleri atar.</summary>
    private static string? CleanKey(string? raw)
    {
        if (raw is null) return null;
        var key = new string(raw
            .Where(ch => !char.IsWhiteSpace(ch) && !char.IsControl(ch) && ch is not ('"' or '\'')
                && char.GetUnicodeCategory(ch) != UnicodeCategory.Format)
            .ToArray());
        return key.Length == 0 ? null : key;
    }

    /// <summary>Anahtarın işe yaramayacağı baştan belliyse nedenini, değilse null döner. Anahtarın kendisi yazılmaz.</summary>
    private static string? FindKeyProblem(string key, Uri baseUri)
    {
        if (key.StartsWith("sb_publishable_", StringComparison.Ordinal))
            return "publishable (herkese açık) anahtar girilmiş.";
        if (!key.All(ch => char.IsAsciiLetterOrDigit(ch) || ch is '_' or '-' or '.'))
            return "anahtarda geçersiz karakter var; gizlenmiş (••••) hâli kopyalanmış olabilir.";
        if (!key.StartsWith("eyJ", StringComparison.Ordinal))
            return null;

        // Eski tip anahtar JWT'dir: rolü ve ait olduğu proje içinde yazar
        try
        {
            var payload = key.Split('.')[1].Replace('-', '+').Replace('_', '/');
            payload = payload.PadRight(payload.Length + (4 - payload.Length % 4) % 4, '=');
            using var doc = JsonDocument.Parse(Convert.FromBase64String(payload));
            if (doc.RootElement.TryGetProperty("role", out var role) && role.GetString() != "service_role")
                return "service_role yerine anon (herkese açık) anahtar girilmiş.";
            if (baseUri.Host.EndsWith(".supabase.co", StringComparison.OrdinalIgnoreCase)
                && doc.RootElement.TryGetProperty("ref", out var projectRef)
                && !baseUri.Host.StartsWith(projectRef.GetString() + ".", StringComparison.OrdinalIgnoreCase))
                return "anahtar, Supabase:Url'deki projeye değil başka bir projeye ait.";
            return null;
        }
        catch (Exception ex) when (ex is FormatException or JsonException or IndexOutOfRangeException or InvalidOperationException)
        {
            return "anahtar eksik ya da bozuk kopyalanmış.";
        }
    }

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
