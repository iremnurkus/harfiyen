using System.Text.Json.Serialization;
using Harfiyen.Api.Hubs;
using Harfiyen.Api.Services;

var builder = WebApplication.CreateBuilder(args);

// Render (ve benzeri barındırma servisleri) dinlenecek portu PORT ortam değişkeniyle verir.
var port = Environment.GetEnvironmentVariable("PORT");
if (!string.IsNullOrWhiteSpace(port))
{
    builder.WebHost.UseUrls($"http://0.0.0.0:{port}");
}

builder.Services.AddControllers()
    .AddJsonOptions(options =>
    {
        options.JsonSerializerOptions.Converters.Add(new JsonStringEnumConverter());
    });

builder.Services.AddOpenApi();
builder.Services.AddSignalR()
    .AddJsonProtocol(options =>
    {
        options.PayloadSerializerOptions.Converters.Add(new JsonStringEnumConverter());
    });

builder.Services.AddSingleton<SupabaseRest>();
builder.Services.AddSingleton<QuestionBank>();
builder.Services.AddSingleton<RoomRegistry>();
builder.Services.AddSingleton<QuestionReports>();
// Servisler ters sırayla durur: sorulanlar en son yazılsın diye ilk sırada
builder.Services.AddHostedService<AskedQuestionsPersistenceService>();
builder.Services.AddHostedService<RoomPersistenceService>();
builder.Services.AddHostedService<QuestionPoolRefreshService>();

// İzinli adresler: appsettings'teki Cors:Origins + CORS_ORIGINS ortam değişkeni (virgülle ayrılmış).
var allowedOrigins = (builder.Configuration.GetSection("Cors:Origins").Get<string[]>()
        ?? ["http://localhost:3000"])
    .Concat((builder.Configuration["CORS_ORIGINS"] ?? "")
        .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
    .Select(origin => origin.TrimEnd('/'))
    .Distinct(StringComparer.OrdinalIgnoreCase)
    .ToArray();

builder.Services.AddCors(options =>
{
    options.AddPolicy("Frontend", policy =>
        policy.WithOrigins(allowedOrigins)
            .AllowAnyHeader()
            .AllowAnyMethod()
            .AllowCredentials());
});

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.MapOpenApi();
}

// Render'da HTTPS önündeki vekil sunucuda sonlanır; uygulama içinde yönlendirme gerekmez.
if (string.IsNullOrWhiteSpace(port))
{
    app.UseHttpsRedirection();
}
app.UseCors("Frontend");
app.MapControllers();
app.MapHub<GameHub>("/hubs/game");
// Anahtar ya da hata ayrıntısı içermez. Supabase sorunlu olsa da oyun çalıştığı için durum hep 200/"ok" kalır.
app.MapGet("/health", (QuestionBank questionBank, SupabaseRest supabase) =>
{
    var (count, source) = questionBank.PoolInfo;
    return Results.Ok(new
    {
        status = "ok",
        sorular = count,
        kaynak = source,
        supabase = supabase.Status,
        sonHataKodu = supabase.LastErrorCode
    });
});

app.Run();
