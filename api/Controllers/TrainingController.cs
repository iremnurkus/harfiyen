using Harfiyen.Api.Services;
using Microsoft.AspNetCore.Mvc;

namespace Harfiyen.Api.Controllers;

/// <summary>Antrenman modu: oda ve rakip olmadan soru verir. Cevap denetimi istemcide yapılır, puan tutulmaz.</summary>
[ApiController]
[Route("api/training")]
public sealed class TrainingController(QuestionBank questionBank) : ControllerBase
{
    private const int BatchSize = 20;

    /// <summary>
    /// Havuzu seed'e göre karıştırır ve offset'ten sonraki soruları verir. Aynı seed ile ilerleyen oyuncu
    /// havuz bitene kadar aynı soruyu görmez; havuz bitince boş liste döner.
    /// </summary>
    [HttpGet("questions")]
    [ProducesResponseType<IReadOnlyList<TrainingQuestion>>(StatusCodes.Status200OK)]
    public ActionResult<IReadOnlyList<TrainingQuestion>> GetQuestions(int seed, int offset = 0)
    {
        return Ok(questionBank.GetTrainingQuestions(seed, Math.Max(0, offset), BatchSize)
            .Select(question => new TrainingQuestion(question.Definition, question.Answer))
            .ToArray());
    }
}

public sealed record TrainingQuestion(string Definition, string Answer);
