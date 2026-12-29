# Cyber New Grad Jobs

US cybersecurity jobs for new graduates and people with 0 to 2 years of experience. An agent reads 400+ company job boards every morning and evening (Pacific time) and updates this page.

**Fit:** ★★★ application, product and offensive security · ★★ other security engineering and analyst roles · ★ everything else that qualifies. Edit the words in [config.yml](config.yml).

**Marks:** 🇺🇸 the posting mentions a clearance or US citizenship · 🚫 the posting appears to say no visa sponsorship. No mark does not mean sponsorship is offered, so read the posting.

<!-- JOBS_START -->
<!-- JOBS_END -->

## How it works

1. **Wake up.** [GitHub Actions](.github/workflows/update.yml) checks every 30 minutes whether the 7 am or 6 pm search is due. GitHub can delay scheduled runs, so the search may start later than that.
2. **Read.** [sources.py](agent/sources.py) reads the public Greenhouse, Lever, Ashby and Workday boards in [companies.yml](companies.yml), plus the public list from [HackedRico/2027-cyber-jobs](https://github.com/HackedRico/2027-cyber-jobs).
3. **Judge.** [filters.py](agent/filters.py) keeps US cybersecurity jobs that are not senior and ask for 2 years or less. A plain title like "Security Engineer" gets in only if its description says 2 years or less.
4. **Second opinion (optional).** With an `ANTHROPIC_API_KEY` repo secret, Claude reads each new posting and can reject it ([reader.py](agent/reader.py)).
5. **Publish.** New jobs are added. A job missing from its board twice in a row moves to Closed. If a site does not answer, its jobs stay.

## Run it yourself

```
pip install -r requirements.txt
python -m unittest discover -s tests
python -m agent.run
```

To search right now on GitHub: Actions > Find jobs > Run workflow.

## Credit

The idea, the starting company list and one job feed come from [HackedRico/2027-cyber-jobs](https://github.com/HackedRico/2027-cyber-jobs) (MIT, see [NOTICE](NOTICE)). The agent code here is separate.
