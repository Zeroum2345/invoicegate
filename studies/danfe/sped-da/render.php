<?php
// Prints each XML in /xml as a DANFE with sped-da, in the layout the issue date asks for.
error_reporting(E_ALL & ~E_DEPRECATED);
require '/app/vendor/autoload.php';
foreach (glob('/xml/*.xml') as $file) {
    $xml = file_get_contents($file);
    // Never authorized: without the nfeProc wrapper, sped-da does not look for a protocol.
    $xml = preg_replace('~</?nfeProc[^>]*>~', '', $xml);
    $xml = str_replace('<NFe>', '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">', $xml);
    preg_match('/<dhEmi>(\d{4}-\d{2})/', $xml, $month);
    $class = $month[1] >= '2026-12' ? 'NFePHP\DA\NFe\DanfeRtc' : 'NFePHP\DA\NFe\Danfe';
    file_put_contents('/pdf/' . basename($file, '.xml') . '.pdf', (new $class($xml))->render());
}
