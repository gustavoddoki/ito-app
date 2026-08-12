$ErrorActionPreference = "Stop"

$baseUrl = if ($env:ITO_API_BASE_URL) { $env:ITO_API_BASE_URL.TrimEnd("/") } else { "http://127.0.0.1:8000" }
$suffix = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
$actor = "owner+$suffix@ito.test"
$merchantHeaders = @{ "X-Actor-Email" = $actor }

function Invoke-ItoPost([string]$Path, $Body, $Headers = @{}) {
    Invoke-RestMethod -Method Post -Uri "$baseUrl$Path" -ContentType "application/json" -Headers $Headers -Body ($Body | ConvertTo-Json -Depth 8)
}

function Wait-Ito([scriptblock]$Check, [string]$Description) {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        $result = & $Check
        if ($result) { return $result }
        Start-Sleep -Seconds 1
    }
    throw "Timeout aguardando $Description."
}

$merchant = Invoke-ItoPost "/v1/merchants" @{
    legal_name = "ITO Smoke Ltda"
    trade_name = "ITO Smoke"
    document_number = "12345678000195"
    slug = "ito-smoke-$suffix"
} $merchantHeaders

Invoke-ItoPost "/v1/admin/merchants/$($merchant.id)/approve" @{} @{ "X-Admin-Key" = "local-admin" } | Out-Null
$unit = Invoke-ItoPost "/v1/merchant/units" @{
    merchant_id = $merchant.id
    name = "Unidade piloto"
    address = "Rua ITO, 1"
} $merchantHeaders
$program = Invoke-ItoPost "/v1/merchant/program" @{
    merchant_id = $merchant.id
    name = "ITO Smoke Token"
    token_symbol = "SMK"
    cashback_rate_bps = 500
    tokens_per_real = 100
    max_redemption_bps = 3000
    minimum_purchase_amount = "5.00"
} $merchantHeaders
Invoke-ItoPost "/v1/merchant/program/activate?merchant_id=$($merchant.id)" @{} $merchantHeaders | Out-Null

Wait-Ito {
    try {
        $active = Invoke-RestMethod -Uri "$baseUrl/v1/merchants/$($merchant.id)/program"
        if ($active.status -eq "active") { $active }
    } catch { $null }
} "ativação do programa" | Out-Null

$challenge = Invoke-ItoPost "/v1/auth/register" @{ email = "customer+$suffix@ito.test"; name = "Smoke Customer" }
$tokens = Invoke-ItoPost "/v1/auth/verify" @{ challenge_id = $challenge.challenge_id; code = $challenge.dev_code }
$consumerHeaders = @{ Authorization = "Bearer $($tokens.access_token)" }

$purchase = Invoke-ItoPost "/v1/merchant/purchases" @{
    merchant_id = $merchant.id
    unit_id = $unit.id
    external_reference = "sale-$suffix"
    gross_amount = "80.00"
    token_discount_amount = "20.00"
} $merchantHeaders
$qr = Invoke-ItoPost "/v1/merchant/purchases/$($purchase.id)/qr" @{ expires_in_seconds = 180 } $merchantHeaders
$scanHeaders = @{ Authorization = $consumerHeaders.Authorization; "Idempotency-Key" = "scan-$suffix" }
$cashback = Invoke-ItoPost "/v1/qr/scan" @{ qr_payload = $qr.qr_payload; device_id = "smoke-device" } $scanHeaders

$cashback = Wait-Ito {
    $value = Invoke-RestMethod -Uri "$baseUrl/v1/cashback/$($cashback.id)" -Headers $consumerHeaders
    if ($value.status -eq "confirmed") { $value }
} "confirmação do cashback"
if ($cashback.token_amount -ne 300) { throw "Cashback incorreto: $($cashback.token_amount)." }

$reservationBody = @{
    merchant_id = $merchant.id
    purchase_amount = "20.00"
    requested_token_amount = 200
} | ConvertTo-Json
$reservationJobs = 1..2 | ForEach-Object {
    Start-Job -ScriptBlock {
        param($Url, $Token, $Key, $Body)
        try {
            $value = Invoke-RestMethod -Method Post -Uri $Url -ContentType "application/json" -Headers @{
                Authorization = "Bearer $Token"
                "Idempotency-Key" = $Key
            } -Body $Body
            [pscustomobject]@{ status = 201; id = $value.id; approved = $value.approved_token_amount }
        } catch {
            [pscustomobject]@{ status = [int]$_.Exception.Response.StatusCode; id = $null; approved = 0 }
        }
    } -ArgumentList "$baseUrl/v1/redemptions", $tokens.access_token, "race-$suffix-$_", $reservationBody
}
$concurrent = $reservationJobs | Wait-Job | Receive-Job
$reservationJobs | Remove-Job
if (($concurrent.approved | Measure-Object -Sum).Sum -gt 300 -or ($concurrent.status | Where-Object { $_ -notin 201, 409 })) {
    throw "Concorrência de reserva excedeu o saldo disponível."
}
$concurrent | Where-Object status -eq 201 | ForEach-Object {
    Invoke-ItoPost "/v1/redemptions/$($_.id)/cancel" @{} $consumerHeaders | Out-Null
}

$redemptionHeaders = @{ Authorization = $consumerHeaders.Authorization; "Idempotency-Key" = "redeem-$suffix" }
$redemption = Invoke-ItoPost "/v1/redemptions" @{
    merchant_id = $merchant.id
    purchase_amount = "50.00"
    requested_token_amount = 300
} $redemptionHeaders
Invoke-ItoPost "/v1/redemptions/$($redemption.id)/confirm" @{ qr_payload = $redemption.qr_payload } $merchantHeaders | Out-Null

$redemption = Wait-Ito {
    $value = Invoke-RestMethod -Uri "$baseUrl/v1/redemptions/$($redemption.id)" -Headers $consumerHeaders
    if ($value.status -eq "confirmed") { $value }
} "confirmação do resgate"
$balances = Invoke-RestMethod -Uri "$baseUrl/v1/me/balances" -Headers $consumerHeaders
if ($balances[0].total_balance -ne 0) { throw "Saldo final inconsistente: $($balances[0].total_balance)." }

[pscustomobject]@{
    merchant_id = $merchant.id
    program_id = $program.id
    purchase_id = $purchase.id
    cashback_id = $cashback.id
    cashback_tokens = $cashback.token_amount
    redemption_id = $redemption.id
    redemption_status = $redemption.status
    concurrent_reservation_status = ($concurrent.status | Sort-Object) -join ","
    concurrent_reserved_tokens = ($concurrent.approved | Measure-Object -Sum).Sum
    final_balance = $balances[0].total_balance
} | ConvertTo-Json
