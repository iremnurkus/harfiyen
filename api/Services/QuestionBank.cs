using System.Collections.Concurrent;
using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Harfiyen.Api.Services;

public sealed record QuestionItem(string Definition, string Answer, int LetterCount, int Points);

/// <summary>
/// Harfiyen soru bankası ve 24 harflik pano oluşturucu.
/// 24 Harf: A, B, C, Ç, D, E, F, G, H, İ, K, L, M, N, O, P, R, S, Ş, T, U, Ü, Y, Z
/// 1. Tur: En çok 8 harf
/// 2. Tur: 9 ve daha çok harf (üst sınır yok)
/// Puan: harf sayısı x 10
/// Her harf kutusundaki sorunun cevabında o harf mutlaka yer alır.
/// </summary>
public sealed class QuestionBank
{
    private static readonly CultureInfo TrCulture = new("tr-TR");

    public static readonly string[] AllowedBoardLetters =
    [
        "A", "B", "C", "Ç", "D", "E", "F", "G", "H", "İ",
        "K", "L", "M", "N", "O", "P", "R", "S", "Ş", "T",
        "U", "Ü", "Y", "Z"
    ];

    // Havuz değişebildiği için (Supabase'den periyodik yenileme) tek parça halinde değiştirilir.
    private sealed record PoolSnapshot(
        IReadOnlyList<QuestionItem> AllQuestions, IReadOnlySet<string> PoolAnswers, string Source);

    private volatile PoolSnapshot _pool;
    // Cevap -> en son sorulduğu an. Tüm odalar için ortaktır; yeni panolarda en eski sorulanlar önce seçilir.
    private readonly ConcurrentDictionary<string, DateTime> _lastAsked = new(StringComparer.Ordinal);
    // harfiyen_sorulanlar tablosuna henüz yazılmamış kayıtlar (yalnızca Supabase etkinken dolar).
    private readonly ConcurrentDictionary<string, DateTime> _pendingAsked = new(StringComparer.Ordinal);
    private volatile bool _askedLoaded;
    private readonly SupabaseRest _supabase;
    private readonly ILogger<QuestionBank> _logger;

    public QuestionBank(SupabaseRest supabase, ILogger<QuestionBank> logger)
    {
        _supabase = supabase;
        _logger = logger;
        _pool = BuildPool([], SourceFallback);

        if (supabase.IsEnabled)
        {
            try
            {
                // Uygulama açılışında bir kez, eşzamanlı olarak yüklenir.
                RefreshFromSupabaseAsync().GetAwaiter().GetResult();
                LoadAskedAtStartup();
                if (_pool.PoolAnswers.Count > 0)
                    return;
                logger.LogWarning("Supabase'deki harfiyen_sorular tablosunda onaylı soru yok, havuz.jsonl denenecek.");
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "Soru havuzu Supabase'den okunamadı, havuz.jsonl denenecek.");
            }
        }

        LoadFromFile();
    }

    private const string SourceSupabase = "supabase";
    private const string SourceFile = "dosya";
    private const string SourceFallback = "yedek";

    public int PoolCount => _pool.PoolAnswers.Count;

    /// <summary>Oyundaki soru sayısı ve nereden geldiği: "supabase" | "dosya" | "yedek".</summary>
    public (int Count, string Source) PoolInfo
    {
        get
        {
            var pool = _pool;
            return (pool.PoolAnswers.Count > 0 ? pool.PoolAnswers.Count : pool.AllQuestions.Count, pool.Source);
        }
    }

    public bool IsPoolFromSupabase => _pool.Source == SourceSupabase;

    /// <summary>Tanımı ve cevabı birebir uyan soruyu bulur; oyunda yoksa null.</summary>
    public QuestionItem? FindQuestion(string? definition, string? answer) =>
        _pool.AllQuestions.FirstOrDefault(q => q.Answer == answer && q.Definition == definition);

    /// <summary>harfiyen_sorular tablosundaki onaylı soruları yeniden okur.</summary>
    public async Task RefreshFromSupabaseAsync(CancellationToken ct = default)
    {
        var rows = await _supabase.SelectAllAsync<SoruRow>(
            "harfiyen_sorular?select=tanim,cevap&durum=eq.onaylandi&order=id", ct);

        if (rows.Count == 0 && _pool.PoolAnswers.Count > 0)
        {
            _logger.LogWarning("Supabase'de onaylı soru bulunamadı; mevcut havuz korunuyor.");
            return;
        }

        var previous = _pool;
        _pool = BuildPool(rows.Select(r => (r.Tanim, r.Cevap)), SourceSupabase);
        if (_pool.PoolAnswers.Count != previous.PoolAnswers.Count || _pool.Source != previous.Source)
        {
            _logger.LogInformation("Soru havuzu Supabase'den yüklendi: {Count} soru", _pool.PoolAnswers.Count);
        }
    }

    private sealed record SoruRow(string? Tanim, string? Cevap);

    private const string AskedTable = "harfiyen_sorulanlar";

    private sealed record SorulanRow(
        [property: JsonPropertyName("cevap")] string Cevap,
        [property: JsonPropertyName("soruldu")] DateTimeOffset Soruldu);

    private void LoadAskedAtStartup()
    {
        try
        {
            LoadAskedAsync().GetAwaiter().GetResult();
        }
        catch (Exception ex)
        {
            // AskedQuestionsPersistenceService daha sonra yeniden dener
            _logger.LogWarning(ex, "Son sorulanlar Supabase'den okunamadı; şimdilik yalnızca bellekte tutulacak.");
        }
    }

    /// <summary>Son sorulanları tablodan okuyup bellektekilerle birleştirir; daha yeni olan tarih kalır.</summary>
    private async Task LoadAskedAsync(CancellationToken ct = default)
    {
        var rows = await _supabase.SelectAllAsync<SorulanRow>(
            $"{AskedTable}?select=cevap,soruldu&order=cevap", ct);

        foreach (var row in rows)
        {
            var askedAt = row.Soruldu.UtcDateTime;
            _lastAsked.AddOrUpdate(row.Cevap, askedAt, (_, previous) => askedAt > previous ? askedAt : previous);

            // Tablodaki kayıt daha yeniyse bekleyen eski kayıt onu ezmesin
            if (_pendingAsked.TryGetValue(row.Cevap, out var pending) && pending <= askedAt)
                _pendingAsked.TryRemove(KeyValuePair.Create(row.Cevap, pending));
        }

        _askedLoaded = true;
        _logger.LogInformation("Son sorulanlar Supabase'den yüklendi: {Count} kayıt", rows.Count);
    }

    /// <summary>
    /// Bekleyen "soruldu" kayıtlarını tabloya yazar. Tablo henüz okunamadıysa önce onu okur.
    /// Hata olursa kayıtlar beklemede kalır; çağıran sonra yeniden dener.
    /// </summary>
    public async Task SyncAskedAsync(CancellationToken ct = default)
    {
        if (!_askedLoaded)
            await LoadAskedAsync(ct);

        var batch = _pendingAsked.ToArray();
        if (batch.Length == 0) return;

        var rows = batch
            .Select(entry => new SorulanRow(
                entry.Key, new DateTimeOffset(DateTime.SpecifyKind(entry.Value, DateTimeKind.Utc))))
            .ToList();
        await _supabase.UpsertAsync(AskedTable, rows, "cevap", ct);

        // Yazma sürerken aynı cevap yeniden sorulduysa tarihi değişmiştir; o kayıt beklemede kalır
        foreach (var entry in batch)
            _pendingAsked.TryRemove(entry);
    }

    private void LoadFromFile()
    {
        string[] searchPaths =
        [
            Path.Combine(Directory.GetCurrentDirectory(), "havuz.jsonl"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "havuz.jsonl"),
            Path.Combine(AppContext.BaseDirectory, "havuz.jsonl"),
            Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "havuz.jsonl")
        ];

        string? foundPath = searchPaths.FirstOrDefault(File.Exists);
        if (foundPath is null)
        {
            _logger.LogWarning("havuz.jsonl bulunamadı, yalnızca yedek sorular kullanılacak.");
            return;
        }

        try
        {
            var entries = new List<(string?, string?)>();
            foreach (var line in File.ReadLines(foundPath))
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                using var doc = JsonDocument.Parse(line);
                var root = doc.RootElement;
                if (root.TryGetProperty("tanim", out var defProp) &&
                    root.TryGetProperty("cevap", out var ansProp))
                {
                    entries.Add((defProp.GetString(), ansProp.GetString()));
                }
            }

            _pool = BuildPool(entries, SourceFile);
            _logger.LogInformation("Soru havuzu yüklendi: {Count} soru ({Path})", _pool.PoolAnswers.Count, foundPath);
        }
        catch (Exception ex)
        {
            _logger.LogWarning(ex, "havuz.jsonl okunurken hata oluştu, varsayılan sorular kullanılacak.");
        }
    }

    private static PoolSnapshot BuildPool(
        IEnumerable<(string? Definition, string? Answer)> entries, string source)
    {
        var all = new List<QuestionItem>();
        var poolAnswers = new HashSet<string>(StringComparer.Ordinal);

        foreach (var (rawDef, rawAns) in entries)
        {
            var def = rawDef?.Trim();
            var ans = rawAns?.Trim().ToUpper(TrCulture);
            if (string.IsNullOrEmpty(def) || string.IsNullOrEmpty(ans) || !poolAnswers.Add(ans))
                continue;

            var letterCount = ans.Count(ch => ch != ' ');
            all.Add(new QuestionItem(def, ans, letterCount, letterCount * 10));
        }

        // Yedek soruları da ekle
        foreach (var q in AllFallbackQuestions)
        {
            if (!poolAnswers.Contains(q.Answer) && !all.Any(x => x.Answer == q.Answer))
            {
                all.Add(q);
            }
        }

        return new PoolSnapshot(all, poolAnswers, poolAnswers.Count > 0 ? source : SourceFallback);
    }

    /// <summary>Sorunun oyunculara gösterildiğini kaydeder; sonraki panolarda sona bırakılır.</summary>
    public void MarkAsked(string answer, DateTime askedAt)
    {
        var latest = _lastAsked.AddOrUpdate(
            answer, askedAt, (_, previous) => askedAt > previous ? askedAt : previous);

        // Yalnızca tarihi gerçekten değişen cevap tabloya yazılmak üzere bekletilir
        if (_supabase.IsEnabled && latest == askedAt)
            _pendingAsked.AddOrUpdate(
                answer, askedAt, (_, previous) => askedAt > previous ? askedAt : previous);
    }

    /// <summary>
    /// Antrenman için havuzun seed'e göre karıştırılmış bir dilimini verir. Oda oyunlarının
    /// "son sorulanlar" kaydına dokunmaz; yedek sorular yalnızca havuz boşsa kullanılır.
    /// </summary>
    public IReadOnlyList<QuestionItem> GetTrainingQuestions(int seed, int offset, int count)
    {
        var pool = _pool;
        var questions = pool.AllQuestions
            .Where(q => pool.PoolAnswers.Count == 0 || pool.PoolAnswers.Contains(q.Answer))
            .ToArray();
        new Random(seed).Shuffle(questions);
        return questions.Skip(offset).Take(count).ToArray();
    }

    /// <summary>
    /// Verilen tur için, cevabında kutunun harfi bulunan 24 farklı soru üretir.
    /// </summary>
    public IReadOnlyList<(string Letter, QuestionItem Question)> GetBoardQuestions(int round)
    {
        var minLen = round <= 1 ? 1 : 9;
        var maxLen = round <= 1 ? 8 : int.MaxValue;
        var fallback = round <= 1 ? FallbackRound1 : FallbackRound2;
        var pool = _pool;
        // Seçim sürerken başka odalar kayıt ekleyebilir; sıralama sabit bir kopyayla yapılır.
        var lastAsked = new Dictionary<string, DateTime>(_lastAsked, StringComparer.Ordinal);
        var candidatesByLetter = AllowedBoardLetters.ToDictionary(
            letter => letter,
            letter => pool.AllQuestions
                .Concat(fallback.Values)
                .Where(q =>
                    q.LetterCount >= minLen &&
                    q.LetterCount <= maxLen &&
                    ContainsLetter(q.Answer, letter))
                .GroupBy(q => q.Answer)
                .Select(group => group.First())
                // Önce havuzdaki sorular (hiç sorulmayanlar, sonra en eski sorulanlar; eşitler rastgele), yedek sorular yalnızca havuz yetmezse kullanılır
                .OrderBy(q => pool.PoolAnswers.Contains(q.Answer) ? 0 : 1)
                .ThenBy(q => lastAsked.GetValueOrDefault(q.Answer, DateTime.MinValue))
                .ThenBy(_ => Random.Shared.Next())
                .ToList());

        var assignedQuestions = new Dictionary<string, (string Letter, QuestionItem Question)>(
            StringComparer.Ordinal);

        bool TryAssign(string letter, HashSet<string> visitedAnswers)
        {
            foreach (var question in candidatesByLetter[letter])
            {
                if (!visitedAnswers.Add(question.Answer))
                    continue;

                if (!assignedQuestions.TryGetValue(question.Answer, out var current)
                    || TryAssign(current.Letter, visitedAnswers))
                {
                    assignedQuestions[question.Answer] = (letter, question);
                    return true;
                }
            }

            return false;
        }

        foreach (var letter in AllowedBoardLetters
                     .OrderBy(letter => candidatesByLetter[letter].Count))
        {
            if (!TryAssign(letter, new HashSet<string>(StringComparer.Ordinal)))
                throw new InvalidOperationException($"Pano için {letter} harfini içeren uygun cevap bulunamadı.");
        }

        var questionsByLetter = assignedQuestions.Values.ToDictionary(
            assignment => assignment.Letter,
            assignment => assignment.Question,
            StringComparer.Ordinal);

        return AllowedBoardLetters
            .Select(letter => (letter, questionsByLetter[letter]))
            .ToList();
    }

    public static bool ContainsLetter(string answer, string letter)
    {
        return answer.Contains(letter, StringComparison.Ordinal);
    }

    // ─── 1. Tur Yedek Soruları (24 Harfin her biri için 40-80 Puan) ───────────────
    private static readonly Dictionary<string, QuestionItem> FallbackRound1 = new()
    {
        ["A"] = new("Türkiye Cumhuriyeti'nin başkentidir", "ANKARA", 6, 60),
        ["B"] = new("Güneşin doğduğu yönün zıttı olan coğrafi yöndür", "BATI", 4, 40),
        ["C"] = new("Kırşehir'de bulunan tarihi gökbilim medresesidir", "CACABEY", 7, 70),
        ["Ç"] = new("Akdeniz ile Ege'yi birbirine bağlayan tarihi yarımadamızdır", "DATÇA", 5, 50),
        ["D"] = new("Toprağa dikilerek yetişmesi sağlanan genç ağaçtır", "FİDAN", 5, 50),
        ["E"] = new("Gözdeki görüntüyü beyne ileten ağ tabakadır", "RETİNA", 6, 60),
        ["F"] = new("Evrende atom numarası dokuz olan halojen gazıdır", "FLOR", 4, 40),
        ["G"] = new("Genellikle iki direkli ahşap gövdeli yelkenli deniz aracıdır", "GULET", 5, 50),
        ["H"] = new("Ses dalgalarının frekansını ölçmede kullanılan temel birimdir", "HERTZ", 5, 50),
        ["İ"] = new("Gözün ortasında yer alan ve göze rengini veren tabakadır", "İRİS", 4, 40),
        ["K"] = new("Vücutta kanı filtre ederek idrar üreten fasulye biçimli organdır", "BÖBREK", 6, 60),
        ["L"] = new("Gemilerin açıkta dalgalardan korunduğu sığınaktır", "LİMAN", 5, 50),
        ["M"] = new("Elektrik akım şiddetinin uluslararası birimidir", "AMPER", 5, 50),
        ["N"] = new("Atom numarası yetmiş dokuz olan değerli sarı madendir", "ALTIN", 5, 50),
        ["O"] = new("Tiyatroda oyuncunun sahnede tek başına konuşmasıdır", "MONOLOG", 7, 70),
        ["P"] = new("Denizlerde yön bulmaya yarayan manyetik ibreli seyir aletidir", "PUSULA", 6, 60),
        ["R"] = new("Yüzölçümü bakımından dünyanın en geniş ülkesidir", "RUSYA", 5, 50),
        ["S"] = new("Kuzey Afrika'yı kaplayan dünyanın en büyük sıcak çölüdür", "SAHRA", 5, 50),
        ["Ş"] = new("Atmosferik elektrik boşalması sonucu oluşan parlak ışıktır", "ŞİMŞEK", 6, 60),
        ["T"] = new("Güneş sistemindeki halkalarıyla ünlü en büyük ikinci gezegendir", "SATÜRN", 6, 60),
        ["U"] = new("Gezegenlerin etrafında dönen gök cismidir", "UYDU", 4, 40),
        ["Ü"] = new("İnsan kulağındaki vücudun en küçük kemiğidir", "ÜZENGİ", 6, 60),
        ["Y"] = new("Yazın serinlemek veya hayvan otlatmak için çıkılan düzlüktür", "YAYLA", 5, 50),
        ["Z"] = new("Afrika savanlarında yaşayan çizgili memeli hayvandır", "ZEBRA", 5, 50)
    };

    // ─── 2. Tur Yedek Soruları (24 Harfin her biri için 90-150 Puan) ──────────────
    private static readonly Dictionary<string, QuestionItem> FallbackRound2 = new()
    {
        ["A"] = new("Gök cisimlerini ve uzayı inceleyen bilim dalıdır", "ASTRONOMİ", 9, 90),
        ["B"] = new("Gülpembe ve Dönence şarkılarının bestecisidir", "BARIŞ MANÇO", 10, 100),
        ["C"] = new("Resimdeki Gözyaşları şarkısıyla tanınan rock sanatçısıdır", "CEM KARACA", 9, 90),
        ["Ç"] = new("Çok çalışıp aşırı gayret göstermek anlamındaki deyimdir", "DİRSEK ÇÜRÜTMEK", 14, 140),
        ["D"] = new("Çok az ve yetersiz miktarda verilen pay içindir", "DEVEDE KULAK", 11, 110),
        ["E"] = new("Firuze ve Sen Ağlama şarkılarının bestecisidir", "SEZEN AKSU", 9, 90),
        ["F"] = new("Yaptığı iyiliği başa kakmak anlamındaki deyimdir", "KAFASINA KAKMAK", 14, 140),
        ["G"] = new("Bir konu hakkında karşılıklı fikir beyan etmektir", "GÖRÜŞ BİLDİRMEK", 14, 140),
        ["H"] = new("Kum Gibi ve Kafama Sıkar Giderim eserlerinin sahibidir", "AHMET KAYA", 9, 90),
        ["İ"] = new("Belli etmeden gizlice konuşmaları dinlemektir", "KULAK MİSAFİRİ", 13, 130),
        ["K"] = new("Bir sırrı veya gerçeği istemeden ağzından kaçırmaktır", "POT KIRMAK", 9, 90),
        ["L"] = new("Çok öfkelenip kendini tutamamak anlamındaki deyimdir", "KÜPLERE BİNMEK", 13, 130),
        ["M"] = new("Türkiye sınırları içinde denize dökülen en uzun nehirdir", "KIZILIRMAK", 10, 100),
        ["N"] = new("Gönül Dağı ve Zahidem türkülerinin büyük ozanıdır", "NEŞET ERTAŞ", 10, 100),
        ["O"] = new("Evrenin doğasını ve yapısını inceleyen bilim dalıdır", "KOZMOLOJİ", 9, 90),
        ["P"] = new("Bir işi çok ayrıntılı incelemek veya kusur aramaktır", "İPİN UCUNU KAÇIRMAK", 15, 150),
        ["R"] = new("Islak Islak şarkısıyla tanınan merhum sanatçıdır", "BARIŞ AKARSU", 11, 110),
        ["S"] = new("Uzun İnce Bir Yoldayım deyişinin usta ozanıdır", "AŞIK VEYSEL", 10, 100),
        ["Ş"] = new("Zamanın ve fırsatın elden kaçırıldığını anlatan ifadedir", "İŞ İŞTEN GEÇTİ", 12, 120),
        ["T"] = new("Büyük bir tehlikeye göz göre göre atılmaktır", "ATEŞLE OYNAMAK", 14, 140),
        ["U"] = new("Hiç beklenmedik anda çok büyük bir şans elde etmektir", "TALİH KUŞU KONDU", 14, 140),
        ["Ü"] = new("Önceden düşünüp tedbiri elden bırakmamak anlamındadır", "GÖZÜNÜ DÖRT AÇMAK", 14, 140),
        ["Y"] = new("Birbirini sevenlerin dünya evine girmesidir", "DÜNYA EVİNE GİRMEK", 15, 150),
        ["Z"] = new("Uygun zamanı ve fırsatı sabırla beklemektir", "ZAMAN KOLLAMAK", 12, 120)
    };

    private static readonly IEnumerable<QuestionItem> AllFallbackQuestions =
        FallbackRound1.Values.Concat(FallbackRound2.Values);
}
