"""Workspace-level agents that run the studio on their own, on a schedule (Celery beat):

* Autopilot   (every 30 min): keeps the pipeline full, starts runs from briefs, retries failed
                              posts, flags accounts that need reconnecting.
* Analyst     (every 6 h):    learns from post metrics: best posting hours, strongest formats,
                              top posts. Its notes go to the Strategist's next plan.
* Distributor (every 6 h):    shares strong Facebook posts to the workspace's other connected
                              Pages (opt-in), and writes Share kit texts for groups the team
                              shares to by hand.

Facebook removed posting to Groups from its API in 2024, and automated posting into groups or
other people's Pages breaks its spam rules, so group sharing stays one click by a person.
"""
