"""Predeclared, separate research experiment; no production configuration."""
from backtest import TARGETS

SETTINGS={
 'seed':20261022,'developmentSeason':'2024-25','contextSeason':'2023-24','holdoutSeason':'2025-26',
 'developmentSplit':'2025-01-15','minimumFloors':[.6,.7,.8],'maximumIndividualProbability':.95,
 'ticketSizes':list(range(2,9)),'replicates':1,'sixSevenReplicates':4,
 'minimumEarlierAppearances':5,'minimumRecentMinutes':5,'maximumHistoryAgeDays':365,
 'targets':{m:TARGETS[m] for m in ('PTS','REB','AST','FG3M')},
 'ridgeGrid':[.001,.01,.1,1.],'formulations':['role_offset','structure_offset','role_direct'],
 'bootstrapRepetitions':1000,'bootstrapBlockWeeks':2,'sensitivityBlockWeeks':4,
 'originalPopulationBrierTolerance':.002,'originalPopulationLogLossTolerance':.01,
 'contracts':'Synthetic milestones, not historical sportsbook offerings; no odds or ROI.',
 'holdoutStatus':'2025-26 was previously inspected; historical comparison, not new independent validation.',
 'prospectiveSeason':'2026-27','activation':'Disabled: review required before any prospective shadow integration.',
}
