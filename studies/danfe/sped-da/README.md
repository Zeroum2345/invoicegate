# The 60 invoices printed by sped-da

`pdf/` holds the test invoices printed by [sped-da](https://github.com/nfephp-org/sped-da), a generator with its own design. They are in Git so that nobody needs PHP to repeat the study.

To print them again, delete `pdf/`, run `uv run invoicegate study build` from the project's folder (it writes the XMLs and stops), then, with Docker:

```bash
docker run --rm -v "$PWD/studies/danfe/sped-da:/app" composer:2 composer install --ignore-platform-reqs
```

```bash
docker run --rm -v "$PWD/studies/danfe/sped-da:/app" -v "$PWD/data/study/sped-xml:/xml" -v "$PWD/studies/danfe/sped-da/pdf:/pdf" composer:2 php /app/render.php
```
