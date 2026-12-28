using System.Threading.RateLimiting;
using Harfiyen.Api.Services;
using Microsoft.AspNetCore.Mvc;

namespace Harfiyen.Api.Controllers;

public sealed record ReportRequest(string? Definition, string? Answer, string? Reason, string? Note);

/// <summary>Odasız (antrenman) hata bildirimi. Oda içindeki bildirimler GameHub.ReportQuestion'dan gelir.</summary>
[ApiController]
[Route("api/reports")]
public sealed class ReportsController(QuestionBank questions, QuestionReports reports) : ControllerBase
{
    // Uç herkese açık: tablo doldurulamasın diye toplam bildirim hızı sınırlı
    private static readonly FixedWindowRateLimiter Limiter = new(new FixedWindowRateLimiterOptions
    {
        PermitLimit = 30,
        Window = TimeSpan.FromMinutes(1)
    });

    [HttpPost]
    public async Task<IActionResult> Report(ReportRequest request)
    {
        // Yalnızca oyunda gerçekten olan sorular bildirilebilir
        if (questions.FindQuestion(request.Definition, request.Answer) is not { } question)
            return Problem("Bu soru oyunda bulunamadı.", StatusCodes.Status404NotFound);

        using var permit = Limiter.AttemptAcquire();
        if (!permit.IsAcquired)
            return Problem("Şu an çok fazla bildirim var. Biraz sonra tekrar dene.", StatusCodes.Status429TooManyRequests);

        try
        {
            var target = new ReportTarget($"antrenman:{Guid.NewGuid():N}", question.Definition, question.Answer);
            await reports.SaveAsync(target, request.Reason, request.Note);
            return Ok(new { saved = true });
        }
        catch (ArgumentException ex)
        {
            return Problem(ex.Message, StatusCodes.Status400BadRequest);
        }
        catch (InvalidOperationException ex)
        {
            return Problem(ex.Message, StatusCodes.Status503ServiceUnavailable);
        }
    }

    private ObjectResult Problem(string detail, int status) =>
        Problem(detail: detail, statusCode: status, title: "Bildirim gönderilemedi");
}
