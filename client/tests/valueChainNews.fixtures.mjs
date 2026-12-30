// Synthetic GET /insight/value-chain/news answer for the value-chain smokes: value_chain_news.pick's own output for
// valueChain.fixtures.mjs's report and made-up articles. Every company, publisher and address is made up.

export const NEWS = {
  "state": "ready",
  "as_of": "2026-12-10",
  "since": "2026-11-20T09:00:00+09:00",
  "checked_at": "2026-12-10T22:28:00+09:00",
  "periods": {
    "1d": {
      "from": "2026-12-09T15:30:00+09:00",
      "to": "2026-12-11T00:00:00+09:00",
      "covered": "full",
      "chains": {
        "semiconductor": {
          "S1": {
            "count": 2,
            "items": [
              {
                "ticker": "Z10001",
                "name": "합성설계1",
                "return": 0.004,
                "title": "합성설계1, 차량용 칩 설계 계약…내년 상반기 공급",
                "publisher": "합성일보",
                "url": "https://news.example.test/1",
                "published_at": "2026-12-10T14:05:00+09:00"
              },
              {
                "ticker": "Z10002",
                "name": "합성설계2",
                "return": -0.007,
                "title": "합성소자1·합성설계2, 차세대 메모리 공동 개발 협약 체결…2028년 양산을 목표로 공정과 설계를 함께 검증하기로",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/3",
                "published_at": "2026-12-10T10:20:00+09:00"
              }
            ]
          },
          "S4": {
            "count": 1,
            "items": [
              {
                "ticker": "Z10031",
                "name": "합성소자1",
                "return": -0.009,
                "title": "합성소자1·합성설계2, 차세대 메모리 공동 개발 협약 체결…2028년 양산을 목표로 공정과 설계를 함께 검증하기로",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/3",
                "published_at": "2026-12-10T10:20:00+09:00"
              }
            ]
          }
        },
        "battery": {
          "B2": {
            "count": 1,
            "items": [
              {
                "ticker": "Z20011",
                "name": "합성양극재1",
                "return": 0.005,
                "title": "합성양극재1, 북미 공급 계약 해지 공시",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/7",
                "published_at": "2026-12-09T16:40:00+09:00"
              }
            ]
          }
        },
        "shipbuilding": {
          "unstaged": {
            "count": 1,
            "items": [
              {
                "ticker": "Z30031",
                "name": "합성미정1",
                "return": 0.004,
                "title": "합성미정1, 배관 사업부 분할 검토",
                "publisher": "합성일보",
                "url": "https://news.example.test/9",
                "published_at": "2026-12-09T17:00:00+09:00"
              }
            ]
          }
        }
      }
    },
    "1w": {
      "from": "2026-12-02T15:30:00+09:00",
      "to": "2026-12-11T00:00:00+09:00",
      "covered": "full",
      "chains": {
        "semiconductor": {
          "S1": {
            "count": 4,
            "items": [
              {
                "ticker": "Z10001",
                "name": "합성설계1",
                "return": 0.018,
                "title": "합성설계1, 차량용 칩 설계 계약…내년 상반기 공급",
                "publisher": "합성일보",
                "url": "https://news.example.test/1",
                "published_at": "2026-12-10T14:05:00+09:00"
              },
              {
                "ticker": "Z10003",
                "name": "합성설계3",
                "return": 0.041,
                "title": "합성설계3 신임 대표 선임",
                "publisher": "합성일보",
                "url": "https://news.example.test/4",
                "published_at": "2026-12-03T11:00:00+09:00"
              }
            ]
          },
          "S4": {
            "count": 1,
            "items": [
              {
                "ticker": "Z10031",
                "name": "합성소자1",
                "return": -0.022,
                "title": "합성소자1·합성설계2, 차세대 메모리 공동 개발 협약 체결…2028년 양산을 목표로 공정과 설계를 함께 검증하기로",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/3",
                "published_at": "2026-12-10T10:20:00+09:00"
              }
            ]
          }
        },
        "battery": {
          "B2": {
            "count": 1,
            "items": [
              {
                "ticker": "Z20011",
                "name": "합성양극재1",
                "return": -0.01,
                "title": "합성양극재1, 북미 공급 계약 해지 공시",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/7",
                "published_at": "2026-12-09T16:40:00+09:00"
              }
            ]
          }
        },
        "shipbuilding": {
          "H3": {
            "count": 1,
            "items": [
              {
                "ticker": "Z30021",
                "name": "합성조선1",
                "return": -0.012,
                "title": "합성조선1, 가스운반선 두 척 수주",
                "publisher": "합성일보",
                "url": "https://news.example.test/8",
                "published_at": "2026-12-04T10:00:00+09:00"
              }
            ]
          },
          "unstaged": {
            "count": 1,
            "items": [
              {
                "ticker": "Z30031",
                "name": "합성미정1",
                "return": 0.02,
                "title": "합성미정1, 배관 사업부 분할 검토",
                "publisher": "합성일보",
                "url": "https://news.example.test/9",
                "published_at": "2026-12-09T17:00:00+09:00"
              }
            ]
          }
        }
      }
    },
    "1m": {
      "from": "2026-11-10T15:30:00+09:00",
      "to": "2026-12-11T00:00:00+09:00",
      "covered": "partial",
      "chains": {
        "semiconductor": {
          "S1": {
            "count": 4,
            "items": [
              {
                "ticker": "Z10001",
                "name": "합성설계1",
                "return": 0.062,
                "title": "합성설계1, 차량용 칩 설계 계약…내년 상반기 공급",
                "publisher": "합성일보",
                "url": "https://news.example.test/1",
                "published_at": "2026-12-10T14:05:00+09:00"
              },
              {
                "ticker": "Z10003",
                "name": "합성설계3",
                "return": 0.118,
                "title": "합성설계3 신임 대표 선임",
                "publisher": "합성일보",
                "url": "https://news.example.test/4",
                "published_at": "2026-12-03T11:00:00+09:00"
              }
            ]
          },
          "S4": {
            "count": 1,
            "items": [
              {
                "ticker": "Z10031",
                "name": "합성소자1",
                "return": -0.041,
                "title": "합성소자1·합성설계2, 차세대 메모리 공동 개발 협약 체결…2028년 양산을 목표로 공정과 설계를 함께 검증하기로",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/3",
                "published_at": "2026-12-10T10:20:00+09:00"
              }
            ]
          },
          "S6": {
            "count": 1,
            "items": [
              {
                "ticker": "Z10041",
                "name": "합성기판1",
                "return": 0.0004,
                "title": "합성기판1, 기판 공장 증설",
                "publisher": "합성통신",
                "url": "https://news.example.test/5",
                "published_at": "2026-11-25T08:30:00+09:00"
              }
            ]
          }
        },
        "battery": {
          "B2": {
            "count": 1,
            "items": [
              {
                "ticker": "Z20011",
                "name": "합성양극재1",
                "return": 0.08,
                "title": "합성양극재1, 북미 공급 계약 해지 공시",
                "publisher": "합성경제신문",
                "url": "https://news.example.test/7",
                "published_at": "2026-12-09T16:40:00+09:00"
              }
            ]
          }
        },
        "shipbuilding": {
          "H3": {
            "count": 1,
            "items": [
              {
                "ticker": "Z30021",
                "name": "합성조선1",
                "return": -0.031,
                "title": "합성조선1, 가스운반선 두 척 수주",
                "publisher": "합성일보",
                "url": "https://news.example.test/8",
                "published_at": "2026-12-04T10:00:00+09:00"
              }
            ]
          },
          "unstaged": {
            "count": 1,
            "items": [
              {
                "ticker": "Z30031",
                "name": "합성미정1",
                "return": 0.09,
                "title": "합성미정1, 배관 사업부 분할 검토",
                "publisher": "합성일보",
                "url": "https://news.example.test/9",
                "published_at": "2026-12-09T17:00:00+09:00"
              }
            ]
          }
        }
      }
    }
  }
};

export const newsFor = () => structuredClone(NEWS);
