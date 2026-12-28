using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Harfiyen.Api.Services;

/// <summary>Bildirilen soru. Key aynı kalırsa yeni bildirim eskisini günceller.</summary>
public sealed record ReportTarget(
    string Key,
    string Definition,
    string Answer,
    string? PlayerName = null,
    string? RoomCode = null);

/// <summary>
/// Oyuncuların soru hatası bildirimlerini harfiyen_bildirimler tablosuna yazar.
/// Supabase ayarlı değilse çalışma klasöründeki bildirimler.jsonl dosyasına ekler.
/// </summary>
public sealed class QuestionReports(SupabaseRest supabase, ILogger<QuestionReports> logger)
{
    private const string Table = "harfiyen_bildirimler";
    private const string LocalFile = "bildirimler.jsonl";
    private const int MaxNoteLength = 300;

    private static readonly HashSet<string> Reasons = ["tanim", "cevap", "yazim", "diger"];
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping // Türkçe harfler okunur kalsın
    };

    private readonly SemaphoreSlim _fileLock = new(1, 1);

    /// <summary>Geçersiz girdide ArgumentException, kayıt yapılamazsa InvalidOperationException fırlatır.</summary>
    public async Task SaveAsync(ReportTarget target, string? reason, string? note)
    {
        if (reason is null || !Reasons.Contains(reason))
            throw new ArgumentException("Sorunun ne olduğunu seç.");

        note = note?.Trim();
        if (note?.Length > MaxNoteLength)
            throw new ArgumentException($"Açıklama en çok {MaxNoteLength} karakter olabilir.");
        if (reason == "diger" && string.IsNullOrEmpty(note))
            throw new ArgumentException("Sorunu kısaca yaz.");

        var row = new ReportRow(
            target.Key,
            target.Definition,
            target.Answer,
            reason,
            string.IsNullOrEmpty(note) ? null : note,
            target.PlayerName,
            target.RoomCode);

        try
        {
            if (supabase.IsEnabled)
                await supabase.UpsertAsync(Table, row, "anahtar");
            else
                await AppendToFileAsync(row);
        }
        catch (Exception ex)
        {
            // Bildirim kaybolmasın: içeriği sunucu günlüğünde kalır
            logger.LogError(ex, "Hata bildirimi kaydedilemedi: {Bildirim}", JsonSerializer.Serialize(row, JsonOptions));
            throw new InvalidOperationException("Bildirim kaydedilemedi. Biraz sonra tekrar dene.");
        }
    }

    private async Task AppendToFileAsync(ReportRow row)
    {
        await _fileLock.WaitAsync();
        try
        {
            await File.AppendAllTextAsync(LocalFile, JsonSerializer.Serialize(row, JsonOptions) + "\n");
        }
        finally
        {
            _fileLock.Release();
        }
    }

    private sealed record ReportRow(
        [property: JsonPropertyName("anahtar")] string Anahtar,
        [property: JsonPropertyName("tanim")] string Tanim,
        [property: JsonPropertyName("cevap")] string Cevap,
        [property: JsonPropertyName("sebep")] string Sebep,
        [property: JsonPropertyName("aciklama")] string? Aciklama,
        [property: JsonPropertyName("oyuncu")] string? Oyuncu,
        [property: JsonPropertyName("oda_kodu")] string? OdaKodu);
}
