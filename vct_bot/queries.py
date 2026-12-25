"""GraphQL documents for GRID Open Access APIs (api-op.grid.gg).

These queries are taken from the public GRID documentation:
- Central Data Feed: https://docs.grid.gg/public/documentation/api-reference/central-data-feeds/central-data-feed-api
- Series State: https://docs.grid.gg/public/documentation/api-reference/live-data-feed/api-reference-series-state-api

Live use is via the api-op GRID Open Access endpoints in grid_client.py; see production_test_report.md.
The VALORANT-only player fields (headshots, damageDealt) need an inline
fragment on GamePlayerStateValorant; the base GamePlayerState interface does
not define them.
"""

TITLES_QUERY = """
query VctTitles {
  titles {
    id
    name
    nameShortened
  }
}
"""

DISCOVER_SERIES_QUERY = """
query VctDiscoverSeries($startGte: String!, $startLte: String!, $titleId: ID!, $after: String) {
  allSeries(
    filter: {
      startTimeScheduled: { gte: $startGte, lte: $startLte }
      titleIds: { in: [$titleId] }
      types: [ESPORTS]
    }
    orderBy: StartTimeScheduled
    orderDirection: ASC
    first: 50
    after: $after
  ) {
    totalCount
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        startTimeScheduled
        updatedAt
        format {
          name
          nameShortened
        }
        title {
          id
          name
          nameShortened
        }
        tournament {
          id
          name
          nameShortened
        }
        teams {
          baseInfo {
            id
            name
            nameShortened
            logoUrl
          }
          scoreAdvantage
        }
        streams {
          url
        }
      }
    }
  }
}
"""

SERIES_STATE_QUERY = """
query VctSeriesState($id: ID!) {
  seriesState(id: $id) {
    id
    version
    format
    started
    finished
    forfeited
    valid
    updatedAt
    startedAt
    duration
    teams {
      id
      name
      won
      score
    }
    games {
      id
      sequenceNumber
      started
      finished
      forfeited
      paused
      startedAt
      duration
      map {
        name
      }
      teams {
        id
        name
        side
        won
        score
        players {
          id
          name
          character {
            name
          }
          kills
          deaths
          killAssistsGiven
          firstKill
          ... on GamePlayerStateValorant {
            headshots
            damageDealt
            damageTaken
          }
        }
      }
    }
  }
}
"""
