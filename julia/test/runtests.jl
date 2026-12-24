using Test, DataEuropa, DataFrames, JSON3, HTTP
using XLSX, Parquet2, GeoDataFrames   # load the optional readers

const DE = DataEuropa
const LIVE = get(ENV, "DATAEUROPA_OFFLINE", "0") != "1"

@testset "offline helpers" begin
    # No default destination: nothing is written to the working directory unless asked
    @test_throws "needs a destination" download_distribution("https://example.org/x.csv")
    @test pick_lang(JSON3.read("""{"pt":"olá","en":"hi"}"""), "pt") == "olá"
    @test pick_lang(JSON3.read("""{"pt":"olá","en":"hi"}"""), "fr") == "hi"
    @test pick_lang(JSON3.read("""{"de":"hallo"}"""), "fr") == "hallo"
    @test ismissing(pick_lang(nothing))
    f = DE._facets(Dict("catalog" => ["a"]), (country=["PT", "ES"], hvd=true, format="CSV", license=nothing))
    @test f["country"] == ["pt", "es"] && f["is_hvd"] == ["true"] && f["format"] == ["CSV"] && f["catalog"] == ["a"]
    d = JSON3.read("""{"id":"x","title":{"en":"T"},"country":{"id":"pt"},"catalog":{"id":"c"},
        "distributions":[{"format":{"id":"CSV"}},{"format":{"id":"JSON"}},{}],"landing_page":[{"resource":"http://lp"}]}""")
    s = DE.summarise_dataset(d)
    @test s.formats == ["CSV", "JSON"] && s.n_distributions == 3 && s.landing_page == "http://lp"
    b = DE._bbox_params((20, 59.7, 31.6, 70.1))
    @test b["bboxMinLon"] == 20.0 && b["bboxMinLat"] == 59.7 && b["bboxMaxLon"] == 31.6 && b["bboxMaxLat"] == 70.1
    for bad in [(1, 2, 3), (1, 2, 3, 4, 5), ("a", 1, 2, 3), (10, 0, 5, 1), (0, 10, 1, 5), (-200, 0, 0, 1), (0, 0, 1, 95)]
        @test_throws ArgumentError DE._bbox_params(bad)
    end
end

@testset "SPARQL goes by GET" begin   # data.europa.eu refuses POST on /sparql (HTTP 403)
    seen = Ref{Any}(nothing)
    server = HTTP.serve!("127.0.0.1", 0; listenany=true) do req
        seen[] = (req.method, HTTP.queryparams(HTTP.URI(req.target)), HTTP.header(req, "Accept"))
        HTTP.Response(200, """{"head": {}, "boolean": true}""")
    end
    try
        q = "ASK { ?s ?p 'a&b+c' }"
        @test DE._sparql("http://127.0.0.1:$(HTTP.port(server))/sparql", q) === true
        @test seen[] == ("GET", Dict("query" => q), "application/sparql-results+json")
    finally
        close(server)
    end
end

include("conformance.jl")
include("load.jl")
include("cache_resume.jl")
include("geodata.jl")

# A publisher's server that cannot be reached says nothing about this package.
function host_down(url)
    try
        HTTP.head(url; connect_timeout=15, readtimeout=60, retry=false, status_exception=false)
        return false
    catch e
        e isa Union{HTTP.ConnectError,HTTP.TimeoutError} || rethrow()
        println("::warning::live download test skipped: no connection to ", HTTP.URI(url).host)
        return true
    end
end

LIVE && @testset "live API" begin
    df = search_datasets("water"; country="pt", format="CSV", limit=3)
    @test 0 < nrow(df) <= 3
    @test metadata(df, "count") > 0
    id = df.id[1]
    @test get_dataset(id).id == id
    dist = distributions(id)
    @test nrow(dist) > 0 && "url" in names(dist)
    @test occursin("dcat", lowercase(get_rdf(id)))
    fv = facet_values("country"; top=5)
    @test nrow(fv) == 5
    @test count_datasets("water"; country="de") > 0
    rows = collect(iter_datasets("water"; country="mt", max_results=1200, page_size=500))
    @test length(unique(r.id for r in rows)) == length(rows) > 0
    t = sparql("SELECT (COUNT(?s) AS ?n) WHERE { ?s a <http://www.w3.org/ns/dcat#Dataset> }")
    @test parse(Int, t.n[1]) > 1_000_000
    @test sparql("ASK { ?s ?p ?o }") === true
    @test "pt" in catalogues() || length(catalogues()) > 100
    total = count_datasets()
    n = count_datasets(; bbox=(20, 59.7, 31.6, 70.1))
    @test 0 < n < total
    # A small, dated Latin-1 CSV with semicolons on data.gouv.fr (2018 budget of a French commune).
    dist = distributions("5be153fa8b4c417561300530")
    budget = load_distribution(first(eachrow(filter(r -> r.format == "CSV", dist))))
    @test nrow(budget) > 0 && "Dépenses" in names(budget)
    every = distributions("3b26eacb-825d-4bf9-9ef2-9278c4a481ad")
    files = distributions("3b26eacb-825d-4bf9-9ef2-9278c4a481ad"; files_only=true)
    @test 0 < nrow(files) < nrow(every) && all(==("file"), files.kind)
    # A 2 MB CSV on dados.gov.pt whose distribution carries a SHA-1 checksum.
    pt = distributions("68c2be5c43136b247fe74d41")
    row = first(eachrow(filter(r -> isequal(r.checksum_algorithm, "sha1"), pt)))
    host_down(row.url) ? (@test_skip "publisher's server reachable") : mktempdir() do tmp
        data = read(download_distribution(row, joinpath(tmp, "whole.csv")))
        # Resume from half way; the SHA-1 checksum proves the result is exact.
        lm = HTTP.header(HTTP.head(row.url), "Last-Modified")
        @test !isempty(lm)
        write(joinpath(tmp, "half.csv.part"), data[1:length(data) ÷ 2])
        write(joinpath(tmp, "half.csv.part.json"), JSON3.write(Dict("url" => row.url, "validator" => lm)))
        @test read(download_distribution(row, joinpath(tmp, "half.csv"))) == data
    end
end
