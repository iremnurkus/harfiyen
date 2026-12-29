using System.Text.Json;
using System.Text.Json.Serialization;

namespace Harfiyen.Api.Services;

/// <summary>
/// Odaları Supabase'deki harfiyen_odalar tablosunda saklar.
/// Açılışta son 12 saatin odalarını geri yükler; sonra her saniye değişen odaları yazar.
/// 12 saattir değişmeyen ve kimsenin bağlı olmadığı odaları bellekten ve tablodan siler.
/// </summary>
public sealed class RoomPersistenceService(
    RoomRegistry rooms,
    SupabaseRest supabase,
    ILogger<RoomPersistenceService> logger) : BackgroundService
{
    private const string Table = "harfiyen_odalar";
    private static readonly TimeSpan FlushInterval = TimeSpan.FromSeconds(1);
    private static readonly TimeSpan RoomLifetime = TimeSpan.FromHours(12);

    private readonly Dictionary<string, string> _lastSaved = new(StringComparer.Ordinal);
    private readonly Dictionary<string, DateTime> _lastChanged = new(StringComparer.Ordinal);

    public override async Task StartAsync(CancellationToken cancellationToken)
    {
        if (supabase.IsEnabled)
        {
            await RestoreRoomsAsync(cancellationToken);
        }

        await base.StartAsync(cancellationToken);
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        if (!supabase.IsEnabled) return;

        using var timer = new PeriodicTimer(FlushInterval);
        try
        {
            while (await timer.WaitForNextTickAsync(stoppingToken))
            {
                await FlushAsync(stoppingToken);
            }
        }
        catch (OperationCanceledException)
        {
        }

        // Kapanırken son değişiklikleri yaz
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await FlushAsync(cts.Token);
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "Kapanışta odalar Supabase'e yazılamadı.");
        }
    }

    private async Task RestoreRoomsAsync(CancellationToken ct)
    {
        try
        {
            var since = DateTimeOffset.UtcNow - RoomLifetime;
            var rows = await supabase.SelectAllAsync<OdaRow>(
                $"{Table}?select=kod,durum,oyun_basladi,updated_at&updated_at=gte.{Uri.EscapeDataString(since.ToString("O"))}&order=kod",
                ct);

            var now = DateTime.UtcNow;
            foreach (var row in rows)
            {
                try
                {
                    var json = row.Durum.GetRawText();
                    rooms.RestoreRoom(json, row.UpdatedAt?.UtcDateTime ?? now);
                    // Geri yüklenen hali "kaydedilmiş" say, gereksiz yazma olmasın
                    if (rooms.ExportRoom(row.Kod) is { } exported)
                        _lastSaved[row.Kod] = exported.Json;
                    _lastChanged[row.Kod] = row.UpdatedAt?.UtcDateTime ?? now;
                }
                catch (Exception ex)
                {
                    logger.LogWarning(ex, "Oda geri yüklenemedi: {Kod}", row.Kod);
                }
            }

            await supabase.DeleteAsync(
                $"{Table}?updated_at=lt.{Uri.EscapeDataString(since.ToString("O"))}", ct);

            logger.LogInformation("Supabase'den {Count} oda geri yüklendi.", rows.Count);
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "Odalar Supabase'den geri yüklenemedi; boş başlanıyor.");
        }
    }

    private async Task FlushAsync(CancellationToken ct)
    {
        var now = DateTime.UtcNow;
        var changed = new List<(string Kod, string Json, OdaRow Row)>();
        var codes = rooms.RoomCodes;

        foreach (var code in codes)
        {
            if (rooms.ExportRoom(code) is not { } exported)
                continue;

            if (_lastSaved.TryGetValue(code, out var saved) && saved == exported.Json)
            {
                // Değişmedi: çok eskiyse ve kimse bağlı değilse temizle
                if (_lastChanged.TryGetValue(code, out var changedAt)
                    && now - changedAt > RoomLifetime
                    && !rooms.HasConnectedPlayers(code))
                {
                    rooms.RemoveRoom(code);
                    _lastSaved.Remove(code);
                    _lastChanged.Remove(code);
                    try
                    {
                        await supabase.DeleteAsync($"{Table}?kod=eq.{Uri.EscapeDataString(code)}", ct);
                    }
                    catch (Exception ex)
                    {
                        logger.LogWarning(ex, "Eski oda Supabase'den silinemedi: {Kod}", code);
                    }
                }
                continue;
            }

            using var doc = JsonDocument.Parse(exported.Json);
            changed.Add((code, exported.Json, new OdaRow(code, doc.RootElement.Clone(), exported.GameStarted, null)));
        }

        // Kapanan odaları tablodan da sil ki API yeniden başlayınca geri gelmesinler
        foreach (var closed in _lastSaved.Keys.Except(codes).ToList())
        {
            try
            {
                await supabase.DeleteAsync($"{Table}?kod=eq.{Uri.EscapeDataString(closed)}", ct);
                _lastSaved.Remove(closed);
                _lastChanged.Remove(closed);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                // Bir sonraki turda yeniden denenir
                logger.LogWarning(ex, "Kapanan oda Supabase'den silinemedi: {Kod}", closed);
            }
        }

        if (changed.Count == 0) return;

        try
        {
            await supabase.UpsertAsync(Table, changed.Select(c => c.Row).ToList(), "kod", ct);
            foreach (var (kod, json, _) in changed)
            {
                _lastSaved[kod] = json;
                _lastChanged[kod] = now;
            }
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            // Bir sonraki turda yeniden denenir
            logger.LogWarning(ex, "{Count} oda Supabase'e yazılamadı.", changed.Count);
        }
    }

    private sealed record OdaRow(
        [property: JsonPropertyName("kod")] string Kod,
        [property: JsonPropertyName("durum")] JsonElement Durum,
        [property: JsonPropertyName("oyun_basladi")] bool OyunBasladi,
        [property: JsonPropertyName("updated_at"), JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
        DateTimeOffset? UpdatedAt);
}

/// <summary>
/// Soru havuzunu birkaç dakikada bir harfiyen_sorular tablosundan yeniler.
/// Havuz henüz Supabase'den okunamadıysa (açılışta hata) kısa aralıkla yeniden dener.
/// </summary>
public sealed class QuestionPoolRefreshService(
    QuestionBank questionBank,
    SupabaseRest supabase,
    IConfiguration configuration,
    ILogger<QuestionPoolRefreshService> logger) : BackgroundService
{
    private static readonly TimeSpan RetryInterval = TimeSpan.FromSeconds(30);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        if (!supabase.IsEnabled) return;

        var minutes = configuration.GetValue("Supabase:QuestionRefreshMinutes", 5);
        var refreshInterval = TimeSpan.FromMinutes(Math.Max(1, minutes));
        var failing = false;
        try
        {
            while (true)
            {
                await Task.Delay(questionBank.IsPoolFromSupabase ? refreshInterval : RetryInterval, stoppingToken);
                try
                {
                    await questionBank.RefreshFromSupabaseAsync(stoppingToken);
                    failing = false;
                }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    // Sorun sürerken aynı uyarı tekrarlanmaz
                    if (!failing)
                        logger.LogWarning(ex, "Soru havuzu yenilenemedi; mevcut havuzla devam ediliyor, yeniden denenecek.");
                    failing = true;
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
    }
}

/// <summary>
/// Son sorulan cevapları harfiyen_sorulanlar tablosuna yazar; API yeniden başlayınca aynı sorular öne geçmez.
/// Hata olursa kayıtlar bellekte bekler ve daha sonra yeniden denenir.
/// </summary>
public sealed class AskedQuestionsPersistenceService(
    QuestionBank questionBank,
    SupabaseRest supabase,
    ILogger<AskedQuestionsPersistenceService> logger) : BackgroundService
{
    private static readonly TimeSpan FlushInterval = TimeSpan.FromSeconds(2);
    private static readonly TimeSpan RetryInterval = TimeSpan.FromSeconds(30);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        if (!supabase.IsEnabled) return;

        var failing = false;
        try
        {
            while (true)
            {
                await Task.Delay(failing ? RetryInterval : FlushInterval, stoppingToken);
                try
                {
                    await questionBank.SyncAskedAsync(stoppingToken);
                    if (failing)
                        logger.LogInformation("Son sorulanlar yeniden Supabase'e yazılabiliyor.");
                    failing = false;
                }
                // Supabase zaman aşımı da OperationCanceledException'dır; yalnızca kapanışta döngüden çıkılır
                catch (Exception ex) when (!stoppingToken.IsCancellationRequested)
                {
                    // Sorun sürerken aynı uyarı tekrarlanmaz
                    if (!failing)
                        logger.LogWarning(ex, "Son sorulanlar Supabase ile eşitlenemedi; bellekte tutuluyor, yeniden denenecek.");
                    failing = true;
                }
            }
        }
        catch (Exception) when (stoppingToken.IsCancellationRequested)
        {
        }

        // Kapanırken bekleyenleri yaz
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await questionBank.SyncAskedAsync(cts.Token);
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "Kapanışta son sorulanlar Supabase'e yazılamadı.");
        }
    }
}
