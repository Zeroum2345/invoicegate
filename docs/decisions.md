# Decisions

## Planning interview (2026-12-27)

This records what was agreed before building, who decided it, and what is still unverified.

**What invoicegate is:** a tool a company runs on its own machine. It reads a DANFE (the printed form of a Brazilian NF-e invoice) from a PDF or a photo, checks the fields in code, and sends only the doubtful invoices to a person.

**What sets it apart:** it measures how many errors get past the automatic checks, and how many each layer of checks prevents.

### Purpose and scope

"Marcus" means he set it himself. "Accepted" means the AI recommended it and Marcus agreed.

| Decision | Alternatives | Reason | Decided by |
|---|---|---|---|
| Portfolio project; it is not a prototype for the author's company | Serve both | A prototype would bring customer invoices, login and integrations. The company can reuse it later. | Accepted |
| The study is the main point, and the tool must also be useful to companies | A study alone | Marcus did not want just an experiment. | Marcus, changing the recommendation |
| Only NF-e, stating up front "if you have the XML, use the XML" | Add NFS-e or NFC-e for expense claims | Issuers must send the XML or offer it for download, so the tool is for what is left. The XML also gives an exact answer key. | Accepted |
| The company runs it locally, uploads its own files and exports CSV or JSON | Login, several users, ERP integration | It does a real job, and invoices stay on the machine. | Accepted |
| Line items are included: description, quantity, unit price and total | Header and totals only | The sum of the items is one of the best checks. | Accepted |
| One-page invoices only | Several pages | Keeps the first version small. | Accepted |
| The new DANFE layout (NT 2026.010) is the main one; the old one is part of the test | One layout | Old invoices stay in circulation. | Accepted |
| IBS and CBS are read only in the totals | Read them for each item as well | Limits the number of fields. | Accepted |
| No spending, except one final comparison with a strong model, up to US$ 10, on synthetic invoices only | Zero, or paid use throughout | Without it, a limit of the method looks the same as a limit of a small model. Marcus sees an estimate first. | Accepted |
| No deadline: as fast as possible, without rushing | A fixed date | Each delivery must be worth publishing alone. | Marcus |

**Out of scope:** NFS-e, NFC-e, login, ERP integration, Sefaz queries, highlighting where each field was read, and uploads in the public demo.

### Reading and routing

| Decision | Alternatives | Reason | Decided by |
|---|---|---|---|
| Start with a local vision model, `qwen3-vl:8b-instruct` | `qwen3-vl:8b`; OCR plus a text model | On Ollama, `8b` is the thinking variant. Structured output with thinking models has had bugs, reported for other Qwen models. | Accepted |
| A second reading without AI: the text inside digital PDFs, and the barcode | Rules only | The access key does not contain the day or the total, and no rule checks names. | Accepted |
| Fixed, explainable routing rules | The model's own confidence | A person can see why an invoice was stopped. | Accepted |
| A field nothing could check is marked "not checked" and does not block approval | Send all of them to review | The study shows how many errors pass this way. | Accepted |
| A model failure never approves an invoice: one retry, then review | Drop it or approve it | A failure must stay visible. | Accepted |
| Refuse documents that are not NF-e or have several pages; warn about a repeated access key | Try to read everything | Avoids unsupported results and paying the same invoice twice. | Accepted |

An invoice goes to review when a rule fails, the two readings disagree, a critical field is missing, or it is a photo with an unreadable barcode.

### Measurement

| Decision | Alternatives | Reason | Decided by |
|---|---|---|---|
| Always publish escaped errors together with the review rate | Escaped errors alone | Sending everything to review would bring escaped errors to zero. | Accepted |
| The main number counts critical fields only: access key, CNPJ or CPF, number, series, date, total and taxes | Count every field the same | A wrong total matters more than a typo in an address. Other fields are reported separately. | Accepted |
| Compare three levels: no checks, rules, rules plus second reading | One final number | Shows what each layer is worth. | Accepted |
| About 60 tuning invoices and 300 test invoices, each as digital PDF, scan and simulated photo | A smaller test | With zero errors in 300 approved invoices, the real rate could still be about 1%. | Accepted |
| Margins computed per invoice, with results separated by format | Treat the 900 readings as independent | The three versions of an invoice are related. | Accepted |
| Rules and prompt are frozen before the test set is opened | Keep adjusting | Otherwise the test measures the tuning. | Accepted |
| Synthetic invoices only | Real invoices | Marcus believes he has none. | Marcus |
| A second generator (`sped-da`), used only in the test set | BrazilFiscalReport alone | Shows whether the result holds on a design not used for tuning. | Accepted |
| About 30 printed synthetic invoices photographed with a phone, reported as a separate group | Simulated photos only | Shadows, folds and angles are real. The group is too small for a precise rate. | Accepted |
| Sampled audit: a person checks some approved invoices, 5% by default | Show the metric only in the study | A company has no answer key. This estimates its escaped errors, with a margin, and says when the sample is too small. | Accepted |
| A poor final result is published too | Publish only a good one | The aim is to measure. | Accepted |

**Limit:** the study cannot promise the same performance on real invoices, and the README must say so.

### Data, installation and demo

| Decision | Alternatives | Reason | Decided by |
|---|---|---|---|
| SQLite and a local folder, with a button that deletes the invoice and its file | Hosted storage | Invoices hold company and personal data. | Accepted |
| The server accepts connections from the same machine only | Open to the network | There is no login. | Accepted |
| Install with `uv` and Ollama | Docker | Fewer things to install. | Accepted |
| The model address can be changed, with a warning that an external service would receive the invoices | Local only | Allows the final comparison and machines without a GPU. | Accepted |
| Static demo with about 12 synthetic invoices, including escaped errors | Uploads in the demo | No server, no keys and no real invoices. | Accepted |
| Editing with new validation only in the installed version | Rewrite the rules in TypeScript | Two copies of the rules would drift apart. | Accepted |

### Order of work

0. **Short test:** 10 invoices on the target PC. Continue with the vision model if all 10 answers follow the schema, the items table is right in at least 7, and each invoice takes up to 60 seconds. Otherwise, try OCR plus a text model. These limits are a judgment, not a standard.
1. **Study**, from the command line.
2. **Tool:** API, upload, review screen, audit and export.
3. **Showcase:** demo, paid comparison and README in English and Portuguese.

### Facts checked on 2026-12-27

- The first alphanumeric CNPJ was issued on 2026-07-31 ([Agência Gov](https://agenciagov.ebc.com.br/noticias/202607/receita-federal-gera-o-primeiro-cnpj-em-formato-alfanumerico), seen in search results).
- The access key accepts letters in the CNPJ part, and its check digit uses the ASCII code minus 48 ([NT Conjunta 2025.001](https://www.reformatributaria.com/wp-content/uploads/2025/05/CNPJ-alfanumerico.pdf), v1.00, 2025-04-25, section 5).
- Issuers must send the XML or offer it for download; a recipient that cannot issue NF-e may keep the DANFE instead ([Ajuste SINIEF 07/05](https://www.confaz.fazenda.gov.br/legislacao/ajustes/2005/AJ_007_05), clauses 7 and 10; read through a summary, not word for word).
- `qwen3-vl:8b` accepts images, takes 6.2 GB and is Apache 2.0 ([Ollama](https://ollama.com/library/qwen3-vl:8b)). It has the same digest as `8b-thinking` ([tags](https://ollama.com/library/qwen3-vl/tags)).
- [BrazilFiscalReport](https://github.com/Engenere/BrazilFiscalReport) v1.7.0 is LGPL-3.0 and prints both layouts. The old one is marked for removal, so the version must be pinned.
- [sped-da](https://github.com/nfephp-org/sped-da) prints both layouts and offers LGPL, GPL or MIT.

### Still to verify

- The official start date of the new DANFE layout. [Tax360](https://www.tax360.com.br/conteudo/nt-nfe-2026-010-v100-danfe-rtc) says v1.10 moved it from 2026-12-01 to "until January 2027"; the official portal could not be opened.
- Whether both generators print a CNPJ with letters correctly.
- Speed, memory use and structured output of the model on the RTX 5070, with an explicit context size.
- Whether `zxing-cpp` reads the DANFE barcode, in both the numeric and the alphanumeric form.
- Whether a [similar project](https://blog.devgenius.io/i-built-a-vision-ai-that-reads-brazilian-boletos-and-invoices-and-code-that-checks-every-digit-it-22b4b8ce2cc2) already measures escaped errors; the page blocked access.

### Who did what

- **Marcus:** wrote the original plan, asked to be questioned on it, required a tool companies can use, set the pace, and approved every decision above.
- **AI:** checked the sources, questioned the plan and recommended the decisions marked "Accepted".

**Skill:** `grilling` organized the interview into three rounds.

## Stage 0: short test, preparation (2026-12-27)

| Decision | Alternatives | Reason | Decided by |
|---|---|---|---|
| The screen will be in Portuguese and English; code and documents in English | One language | It serves Brazilian companies and foreign recruiters. | Marcus |
| New code and a visual identity of its own, not based on Marcus's earlier project | Reuse its design system | Marcus wants this to be a new project. | Marcus |
| Use the `hallmark` skill for the interface, and `astryx` if it fits | Neither | Asked for by Marcus; `astryx` is evaluated before we write our own components. | Marcus |
| The answer key holds what is printed, not what the XML says | Take it from the XML, as first planned | In the new layout the printed total can include IBS and CBS and differ from `vNF`. | AI, while building |
| An unreadable barcode also sends scanned PDFs to review, not only photos | Photos only | Neither has a second reading left. | Accepted with the plan |
| The model copies the printed text and the code converts it | Ask the model for numbers and dates | Conversion is then testable and always the same. | AI, while building |
| Fictional invoices have no authorization protocol | Mark them as a test environment (`tpAmb=2`) | Both print "SEM VALOR FISCAL", but `tpAmb=2` replaces the recipient's name with a fixed text. | AI, while building |
| Fictional CNPJs use branch 9000 and up | Any valid number | Makes a match with a real company very unlikely. | AI, while building |
| BrazilFiscalReport is pinned to the commit of v1.7.0 | Version 1.6.0 from PyPI | 1.7.0 follows NT 2026.010 v1.10 and was not on PyPI yet. | AI, while building |

### What was checked

- `zxing-cpp` read the barcode of all 10 fictional invoices, rendered from the PDF, with and without letters in the CNPJ. Photos are not tested yet.
- BrazilFiscalReport prints a CNPJ with letters correctly. `sped-da` is not tested yet.
- Ollama 0.40.26 accepted the invoice schema through the OpenAI-style API, with a text model. The vision model is not tested yet.
- According to [Tax360](https://www.tax360.com.br/conteudo/nt-nfe-2026-010-v110-danfe-rtc), v1.10 of NT 2026.010 makes the printed total the final price with the new taxes, and lets printed prices differ from the XML. The official PDF could not be opened, so this is secondhand.

### Known limits

- The "SEM VALOR FISCAL" watermark crosses some fields, which real invoices do not have. It can make reading harder than in real use.
- All products share one NCM, one CFOP and one ICMS rate. The study set needs more variety.

**Where the AI got it wrong:** the approved plan took the answer key from the XML and used `tpAmb=2`. Reading the generator's code showed that both would have damaged the test. An unexpected answer format also crashed the reader until a test caught it.

## Stage 0: short test, result (2026-12-27)

`qwen3-vl:8b-instruct` on Marcus's PC (RTX 5070), called from the Mac over the local network. **The first attempt failed. The second, on 10 new invoices, passed with no margin on the items table.**

| | Attempt 1 | Attempt 2, new invoices | Limit |
|---|---|---|---|
| Answers that follow the schema | 10 of 10 | 10 of 10 | 10 |
| Items table right | 5 of 10 | 7 of 10 | 7 |
| Slowest invoice | 22.9 s | 12.1 s | 60 s |

The three tables counted as wrong in attempt 2 differ only by one accent ("moido" for "moído"). Every number in the ten tables was right.

| Change after attempt 1 | Reason |
|---|---|
| The page is sent as two overlapping images, top and bottom | Small print blurred when the page went as one image. On 6 tuning invoices, wrong issuer CNPJs fell from 5 to 1. |
| The rules for each field are in the prompt, not in the schema | Ollama does not show the schema's descriptions to the model. |
| An empty field is `""`, never `null` | With `null` allowed, one answer had `null` for every amount. |
| An empty tax box and a printed 0,00 count as the same amount | The value is the same. This does not affect the items limit. |

The changes were tuned on 6 separate invoices. Attempt 2 used 10 invoices that had not been read before, and ran once.

**Weak point:** the issuer's CNPJ was wrong in 3 of 10 invoices of attempt 2. All three were the recipient's CNPJ, so their check digits were valid and that rule alone would have let them through. The access key was read right in all 10 and contains the issuer's CNPJ, so comparing the two would have flagged all three.

**What this does not show:** all invoices were clean PDFs from one generator. Scans, photos and the second generator are still untested, and 10 invoices are too few for a rate.

**Where the AI got it wrong:** the first prompt was ambiguous about addresses and empty fields, and relied on schema descriptions the model never saw.

## Stage 1.1: rules in code (2026-12-27)

| Decision | Alternatives | Reason |
|---|---|---|
| A missing field is not a rule failure | Report it here too | It is a reason of its own, decided when routing. |
| The printed total may include the new taxes or not; both are accepted | Require one of them | The new layout allows both and does not say which one is printed. |
| Item totals allow one cent plus the rounding of a 4-decimal unit price | One cent only | The XML can hold more decimals than the paper shows. |
| CNPJs and CPFs made of one repeated character are refused | Trust the arithmetic | 000... and 111... have valid check digits. |

**Checked on the model's 20 real answers** from the short test, leaving out addresses and descriptions: the rules flagged all 11 invoices that had a wrong field and none of the 9 that were right. The sample is small and has only clean PDFs, so this is not a rate.

**What no rule sees:**
- The day of the issue date: the key holds only the year and the month.
- ICMS base and value, and each of CBS, IBS and selective tax, when the total still adds up.
- Two amounts swapped with the same effect on the total, such as freight and insurance.
- Names, addresses and descriptions.
- About 1.6% of single wrong digits in the access key pass its check digit (280 of 17,600 simulated). Some of them are still caught by the comparison with other fields.

**Known limit:** the total does not know about less common amounts, such as import tax or FCP. Those invoices go to review.

- **Marcus:** asked for this step alone.
- **AI:** wrote the tests first, then the rules. The decisions above were made while building.

## Stage 1.2: second reading and routing (2026-12-27)

| Decision | Alternatives | Reason |
|---|---|---|
| An unreadable barcode sends scanned PDFs to review, not only photos | Photos only, as first agreed | Neither has a text layer, so both would go without a second reading. |
| Any disagreement goes to review, even in a description | Critical fields only | It was the agreed rule. It costs reviews: in the short test, 3 of 10 invoices would go to a person only for one accent. To be judged with the tuning invoices. |
| The barcode is tried at five sizes, and its key must pass the key's own check digit | One size; trust the barcode's check digit | One size read about half of the scans. In one of 360 scans the reader returned a wrong key that had passed the barcode's check digit. |

**Known limit:** the text check asks if a value is printed somewhere, not if it is in the right box. Two swapped fields pass it.

## Stage 1.3: the invoices (2026-12-27)

60 invoices for tuning and 300 for the test, each as a digital PDF, a scan and a photo: 1,080 files. In the test, 60 have a CNPJ with letters, 75 use the old layout and 60 were printed by sped-da.

| Decision | Alternatives | Reason |
|---|---|---|
| Invoices vary more: tax rates, ICMS ST, exempt items, small-company regime, CPF recipients, up to 14 items | Keep the short test's invoices | Those were too alike. The sets of the short test changed too, so its old answers cannot be graded again. |
| The answer key and the 60 sped-da PDFs are in Git; the other files are made by a command | Everything in Git | The files take about 520 MB, and the same code makes them again. |
| sped-da invoices never print a total that includes the new taxes | Force it | sped-da 1.2.1 always prints the XML's `vNF`. |
| Scans are 200 or 300 dpi; photos have tilt, shadow, blur, noise and compression | Real devices only | It can be repeated from a seed. 30 real phone photos come later as a separate group. |

**Checked on all files:** each has one page, all say "SEM VALOR FISCAL", and the right answer passes every check in all 360 digital PDFs. The barcode was read in 360 of 360 digital PDFs, 290 of 360 scans and 216 of 360 photos. The others can only go to review, which puts a floor under the review rate: about 19% for scans and 40% for photos.

**Weak point: CNPJs with letters.** Letters make the bars thinner. The barcode was read in 36 of 72 scans and only 6 of 72 photos of those invoices, against 254 of 288 and 210 of 288 of the others. Almost every photo of an invoice with letters will go to a person.

## Stage 1.4: run and report (2026-12-27)

| Decision | Alternatives | Reason |
|---|---|---|
| Raw answers, text layer and barcode are stored; grading happens in the report | Store the grades | Rules can change without calling the model again. |
| A server failure is not saved, and three in a row stop the run | Count it as a model error | It says nothing about the model. The next run tries the file again. |
| An unusable answer is asked once more, with a little randomness | Same request again | At temperature 0 the same answer would come back. |
| "Escaped" is the share of **approved** invoices with a wrong critical field | Share of all invoices | It is the risk for whoever trusts an approval. The review rate is always beside it. |

The report was checked with a pretend model that makes known mistakes: it must return exactly the planted counts.

**First look at the real model on scans and photos** (6 tuning invoices, 18 files): all 18 answers followed the schema, in at most 13 s. The issuer's CNPJ was wrong in 8 of 18. No critical error got past the rules. This is far too small for a rate.

**Where the AI got it wrong:** it wrote that a wrong barcode was "very unlikely" and found one when checking every file.

- **Marcus:** asked for these three steps, and to stop before the real run.
- **AI:** made the decisions above while building.
