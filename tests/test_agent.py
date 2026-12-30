import unittest
from datetime import date, datetime
from unittest import mock
from zoneinfo import ZoneInfo

from agent import discover, filters, render, run, sources

PT = ZoneInfo("America/Los_Angeles")


def job(title, location="Austin, TX", description="", **extra):
    return {"title": title, "location": location, "description": description, **extra}


class Filters(unittest.TestCase):
    def verdict(self, *a, **k):
        return filters.judge(job(*a, **k))

    def test_accepts(self):
        self.assertEqual(self.verdict("Security Engineer, New Grad")[0], "newgrad")
        self.assertEqual(self.verdict("Application Security Engineer I")[0], "early")
        self.assertEqual(self.verdict("Security Engineer", description="<li>1+ years of experience</li>")[0], "early")
        self.assertEqual(self.verdict("Software Engineer, New Grad", security_company=True)[0], "newgrad")

    def test_rejects(self):
        for args, why in [(("Senior Security Engineer",), "title"), (("Security Engineer III",), "title"),
                          (("Security Guard I",), "title"), (("Software Engineer, New Grad",), "title"),
                          (("Security Intern",), "internship"), (("Security Engineer",), "level not stated"),
                          (("Security Analyst I", "Toronto, Canada"), "location"),
                          (("Cybersecurity Analyst II", "Austin, TX", "Requires 5+ years of experience"), "years")]:
            self.assertEqual(self.verdict(*args), ("", why), args)

    def test_guard_jobs_stay_out(self):
        self.assertEqual(self.verdict("Security Specialist I", description="Walk the building and check badges")[1], "not computer security")
        self.assertEqual(self.verdict("Security Specialist I", description="Tune the SIEM, firewall and endpoint tools")[0], "early")
        self.assertEqual(self.verdict("Armed Security Associate")[1], "title")

    def test_years(self):
        y = filters.years_required
        self.assertEqual(y("BS and 2 years of experience, or MS and 0 years of experience"), 0)
        self.assertEqual(y("1+ years of Python experience\n5+ years of security experience"), 5)
        self.assertEqual(y("<h3>Preferred</h3><li>5 years of experience</li>"), None)
        self.assertEqual(y("two (2) years of experience"), 2)
        self.assertEqual(y("Our company has 20 years of history"), None)

    def test_location(self):
        for good in ("Remote", "Remote, US", "Reston, VA", "London, UK; New York, NY", "San Francisco"):
            self.assertTrue(filters.is_us(good), good)
        for bad in ("Remote, Canada", "London, UK", "Bengaluru, India", "", "GB only"):
            self.assertFalse(filters.is_us(bad), bad)

    def test_flags(self):
        self.assertTrue(filters.flags("Must be a U.S. citizen")["clearance"])
        self.assertFalse(filters.flags("No security clearance needed")["clearance"])
        self.assertTrue(filters.flags("We are unable to provide visa sponsorship")["no_sponsorship"])
        self.assertFalse(filters.flags("We sponsor visas")["no_sponsorship"])


class Keys(unittest.TestCase):
    def test_same_job_from_two_sources(self):
        k = sources.job_key
        self.assertEqual(k("https://boards.greenhouse.io/spacex/jobs/88?gh_jid=88"), k("https://job-boards.greenhouse.io/spacex/jobs/88"))
        self.assertEqual(k("https://a.wd1.myworkdayjobs.com/en-US/X/job/Austin/Role_R1-1"), k("https://a.wd1.myworkdayjobs.com/X/job/Reston/Role_R1"))


class Sources(unittest.TestCase):
    def test_board_shapes(self):
        listing = {"jobs": [{"id": 5, "title": "Security Engineer I", "location": {"name": "Remote"}, "company_name": "Acme",
                             "first_published": "2026-12-01T10:00:00-05:00"}, {"id": 6, "title": "Chef", "location": {"name": "Austin, TX"}}]}
        full = {"content": "&lt;p&gt;x&lt;/p&gt;", "offices": [{"location": "Canada"}]}
        with mock.patch.object(sources, "fetch", side_effect=[listing, full]):
            got = sources.greenhouse({"slug": "a"})
        self.assertEqual((got[0]["posted"], got[0]["location"], len(got)), ("2026-12-01", "Remote; Canada", 2))
        with mock.patch.object(sources, "fetch", return_value=None), mock.patch.object(sources, "WORKDAY_PAUSE", 0):
            for read in sources.READERS.values():
                self.assertIsNone(read({"slug": "a", "tenant": "a", "instance": "wd1", "board": "b"}))


class Discover(unittest.TestCase):
    def test_company_from_page_address(self):
        for url, slug in (("https://jobs.lever.co/acme/123", "acme"), ("https://boards.greenhouse.io/embed/job_board?for=acme", "acme"),
                          ("https://jobs.ashbyhq.com/robots.txt", ""), ("https://jobs.lever.co/", "")):
            self.assertEqual(discover.slug_of(url), slug)


class Clock(unittest.TestCase):
    def due(self, now, last):
        return run.slot_due(datetime(2026, 12, 29, *now, tzinfo=PT), ["07:00", "18:00"], last)

    def test_slots(self):
        self.assertTrue(self.due((7, 11), "2026-12-28T18:11:00-08:00"))
        self.assertFalse(self.due((7, 41), "2026-12-29T07:11:00-08:00"))
        self.assertTrue(self.due((20, 0), "2026-12-29T07:11:00-08:00"))
        self.assertFalse(self.due((6, 0), "2026-12-28T21:00:00-08:00"))
        self.assertTrue(self.due((6, 0), None))


class Merge(unittest.TestCase):
    NOW = datetime(2026, 12, 29, 7, 11, tzinfo=PT)
    ROW = {"key": "k", "board": "lever:a", "first_seen": "2026-12-01T07:00", "url": "u"}

    def go(self, old, boards, raw=()):
        return run.merge(old, {}, set(raw), boards, self.NOW, 30)

    def test_closes_only_after_two_misses(self):
        once = self.go([self.ROW], {"lever:a": [{}]})
        self.assertNotIn("closed_on", once[0])
        self.assertEqual(self.go(once, {"lever:a": [{}]})[0]["closed_on"], "2026-12-29")

    def test_silent_board_closes_nothing(self):
        for answer in (None, []):
            self.assertEqual(self.go([self.ROW], {"lever:a": answer}), [self.ROW])

    def test_quick_search_leaves_other_companies_alone(self):
        self.assertEqual(run.merge([self.ROW], {}, set(), {}, self.NOW, 30, {"lever:a"}), [self.ROW])

    def test_drops_job_that_stopped_qualifying(self):
        self.assertEqual(self.go([self.ROW], {"lever:a": [{}]}, ["k"]), [])


class Render(unittest.TestCase):
    def test_employer_text_cannot_inject_markup(self):
        self.assertNotRegex(render.cell("a|b <img src=x> [x](http://e) @me"), r"[|<\[@]")
        self.assertEqual(render.safe_url("javascript:alert(1)"), "")
        self.assertEqual(render.safe_url('https://a.com/"onclick'), "")

    def test_same_role_in_many_cities_is_one_row(self):
        base = {"company": "A", "title": "T", "stars": 2, "posted": "2026-12-01", "first_seen": "2026-12-01", "url": "https://a.com",
                "clearance": False, "no_sponsorship": False, "category": "c"}
        self.assertEqual(render.table([{**base, "location": x} for x in ("X", "Y")]).count("\n"), 3)
        self.assertFalse(render.is_new(base, date(2026, 12, 29)))


if __name__ == "__main__":
    unittest.main()
