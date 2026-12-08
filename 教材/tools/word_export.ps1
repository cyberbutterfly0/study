param(
    [Parameter(Mandatory = $true)][string]$InputDocx,
    [Parameter(Mandatory = $true)][string]$OutputPdf,
    [Parameter(Mandatory = $true)][string]$ReportJson
)

$ErrorActionPreference = "Stop"
$word = $null
$doc = $null
try {
    $inputPath = [System.IO.Path]::GetFullPath($InputDocx)
    $pdfPath = [System.IO.Path]::GetFullPath($OutputPdf)
    $reportPath = [System.IO.Path]::GetFullPath($ReportJson)
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($pdfPath)) | Out-Null
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($reportPath)) | Out-Null

    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.Options.UpdateFieldsAtPrint = $true
    $word.Options.UpdateLinksAtPrint = $false
    $doc = $word.Documents.Open($inputPath)

    # Update fields in the main story and every header/footer story.
    $null = $doc.Fields.Update()
    foreach ($story in $doc.StoryRanges) {
        $range = $story
        while ($null -ne $range) {
            $null = $range.Fields.Update()
            $range = $range.NextStoryRange
        }
    }
    foreach ($toc in $doc.TablesOfContents) {
        $toc.Update() | Out-Null
    }
    $doc.Repaginate()
    foreach ($toc in $doc.TablesOfContents) {
        $toc.UpdatePageNumbers() | Out-Null
    }
    $doc.Repaginate()
    $doc.Save()

    $tocReport = @()
    for ($index = 1; $index -le $doc.TablesOfContents.Count; $index++) {
        $toc = $doc.TablesOfContents.Item($index)
        $tocReport += [ordered]@{
            index = $index
            paragraphs = $toc.Range.Paragraphs.Count
            textCharacters = $toc.Range.Text.Length
            includeHyperlinks = $toc.UseHyperlinks
        }
    }

    # wdExportFormatPDF=17; wdExportOptimizeForPrint=0; wdExportAllDocument=0;
    # wdExportDocumentWithMarkup=0; wdExportCreateHeadingBookmarks=1.
    $doc.ExportAsFixedFormat($pdfPath, 17, $false, 0, 0, 1, 9999, 0, $true, $true, 1, $true, $true, $false)

    $report = [ordered]@{
        input = $inputPath
        pdf = $pdfPath
        wordVersion = $word.Version
        pages = $doc.ComputeStatistics(2)
        tablesOfContents = $tocReport
        bookmarks = $doc.Bookmarks.Count
        hyperlinks = $doc.Hyperlinks.Count
        pdfBytes = (Get-Item -LiteralPath $pdfPath).Length
        updatedFields = $true
        exported = $true
    }
    $report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $reportPath -Encoding UTF8
}
catch {
    Write-Error ("Word COM export failed: " + $_.Exception.Message)
    exit 1
}
finally {
    if ($null -ne $doc) {
        try { $doc.Close(0) } catch { }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) } catch { }
    }
    if ($null -ne $word) {
        try { $word.Quit() } catch { }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch { }
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
