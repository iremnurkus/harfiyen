using System.Globalization;
using System.Text.Json;

namespace Harfiyen.Api.Services;

public sealed record QuestionItem(string Definition, string Answer, int LetterCount, int Points);

/// <summary>
/// Harfiyen soru bankası ve 24 harflik pano oluşturucu.
/// 24 Harf: A, B, C, Ç, D, E, F, G, H, İ, K, L, M, N, O, P, R, S, Ş, T, U, Ü, Y, Z
/// 1. Tur: 4-8 Harf (40-80 Puan)
/// 2. Tur: 9-15 Harf (90-150 Puan)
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

    private readonly List<QuestionItem> _allQuestions = [];
    // havuz.jsonl'dan gelen cevaplar: tahta kurulurken yedek (koda gömülü) sorulardan önce denenir
    private readonly HashSet<string> _poolAnswers = new(StringComparer.Ordinal);
    private readonly Random _rng = new();

    public QuestionBank(ILogger<QuestionBank> logger)
    {
        LoadQuestions(logger);
    }

    private void LoadQuestions(ILogger<QuestionBank> logger)
    {
        string[] searchPaths =
        [
            Path.Combine(Directory.GetCurrentDirectory(), "havuz.jsonl"),
            Path.Combine(Directory.GetCurrentDirectory(), "..", "havuz.jsonl"),
            Path.Combine(AppContext.BaseDirectory, "havuz.jsonl"),
            Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "havuz.jsonl")
        ];

        string? foundPath = searchPaths.FirstOrDefault(File.Exists);

        if (foundPath is not null)
        {
            try
            {
                foreach (var line in File.ReadLines(foundPath))
                {
                    if (string.IsNullOrWhiteSpace(line)) continue;
                    using var doc = JsonDocument.Parse(line);
                    var root = doc.RootElement;
                    if (root.TryGetProperty("tanim", out var defProp) &&
                        root.TryGetProperty("cevap", out var ansProp))
                    {
                        var def = defProp.GetString()?.Trim();
                        var ans = ansProp.GetString()?.Trim().ToUpper(TrCulture);
                        if (!string.IsNullOrEmpty(def) && !string.IsNullOrEmpty(ans))
                        {
                            var letterCount = ans.Count(ch => ch != ' ');
                            var points = letterCount * 10;
                            _allQuestions.Add(new QuestionItem(def, ans, letterCount, points));
                            _poolAnswers.Add(ans);
                        }
                    }
                }
                logger.LogInformation("Soru havuzu yüklendi: {Count} soru ({Path})", _allQuestions.Count, foundPath);
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "havuz.jsonl okunurken hata oluştu, varsayılan sorular kullanılacak.");
            }
        }

        // Yedek soruları da ekle
        foreach (var q in AllFallbackQuestions)
        {
            if (!_allQuestions.Any(x => x.Answer == q.Answer))
            {
                _allQuestions.Add(q);
            }
        }
    }

    /// <summary>
    /// Verilen tur için, cevabında kutunun harfi bulunan 24 farklı soru üretir.
    /// </summary>
    public IReadOnlyList<(string Letter, QuestionItem Question)> GetBoardQuestions(int round)
    {
        var minLen = round <= 1 ? 4 : 9;
        var maxLen = round <= 1 ? 8 : 15;
        var fallback = round <= 1 ? FallbackRound1 : FallbackRound2;
        var candidatesByLetter = AllowedBoardLetters.ToDictionary(
            letter => letter,
            letter => _allQuestions
                .Concat(fallback.Values)
                .Where(q =>
                    q.LetterCount >= minLen &&
                    q.LetterCount <= maxLen &&
                    ContainsLetter(q.Answer, letter))
                .GroupBy(q => q.Answer)
                .Select(group => group.First())
                // Önce havuzdaki sorular (kendi içinde rastgele), yedek sorular yalnızca havuz yetmezse kullanılır
                .OrderBy(q => _poolAnswers.Contains(q.Answer) ? 0 : 1)
                .ThenBy(_ => _rng.Next())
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
