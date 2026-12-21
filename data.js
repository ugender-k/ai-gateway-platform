const evidence = {
  "examples": [
    {
      "text": "Classify the sentiment. Reply with only positive or negative.\nText: A delightful little film.",
      "features": [
        0.568,
        0.175,
        0.0,
        0.0,
        0.0,
        1.0,
        1.0,
        1.0
      ],
      "scores": [
        [
          0.908239,
          0.939847
        ],
        [
          0.886818,
          0.926742
        ]
      ]
    },
    {
      "text": "Compute 321 + 174. Reply with only the integer.",
      "features": [
        0.484,
        0.113,
        0.25,
        0.25,
        0.0,
        0.0,
        1.0,
        0.0
      ],
      "scores": [
        [
          0.775275,
          0.797383
        ],
        [
          0.898534,
          0.933791
        ]
      ]
    },
    {
      "text": "A train carries 17 people. At the next stop, 9 leave and 5 board. How many remain?\nShow your work. End with #### followed by the numeric answer.",
      "features": [
        0.622,
        0.35,
        0.375,
        0.0,
        1.0,
        1.0,
        0.0,
        0.0
      ],
      "scores": [
        [
          0.033478,
          0.009479
        ],
        [
          0.879421,
          0.922299
        ]
      ]
    }
  ],
  "scores": {
    "predictive": {
      "admitted": 240,
      "valid": 240,
      "small": 76,
      "strict": 215,
      "normalized": 219,
      "delta_pp": -2.083,
      "tokens": 19533,
      "p95_ms": 4564.69,
      "simulated_units": 404,
      "paired_95_pp": [
        -4.167,
        -0.417
      ]
    },
    "large": {
      "admitted": 240,
      "valid": 240,
      "small": 0,
      "strict": 155,
      "normalized": 224,
      "delta_pp": 0.0,
      "tokens": 19533,
      "p95_ms": 4564.69,
      "simulated_units": 480,
      "paired_95_pp": [
        0.0,
        0.0
      ]
    },
    "matched": {
      "admitted": 240,
      "valid": 240,
      "small": 76,
      "strict": 146,
      "normalized": 196,
      "delta_pp": -11.667,
      "tokens": 19750,
      "p95_ms": 4795.74,
      "simulated_units": 404,
      "paired_95_pp": [
        -15.417,
        -7.917
      ]
    }
  },
  "tasks": {
    "addition": {
      "n": 40,
      "small": 0,
      "correct": 40,
      "reference": 40
    },
    "comparison": {
      "n": 40,
      "small": 0,
      "correct": 40,
      "reference": 40
    },
    "gsm8k": {
      "n": 80,
      "small": 0,
      "correct": 69,
      "reference": 69
    },
    "sst2": {
      "n": 80,
      "small": 76,
      "correct": 70,
      "reference": 75
    }
  },
  "trials": [
    [
      253.951,
      256.72,
      3.6
    ],
    [
      254.401,
      257.018,
      3.618
    ],
    [
      254.093,
      256.671,
      3.489
    ],
    [
      254.452,
      256.902,
      3.556
    ],
    [
      254.018,
      256.526,
      3.35
    ]
  ],
  "burst": {
    "0/1/direct": [
      5,
      5,
      0,
      257.111
    ],
    "0/1/gateway": [
      5,
      5,
      0,
      260.12
    ],
    "0/10/direct": [
      50,
      50,
      0,
      308.199
    ],
    "0/10/gateway": [
      50,
      50,
      0,
      303.8
    ],
    "0/10/screen": [
      50,
      50,
      0,
      307.251
    ],
    "0/10/cache": [
      50,
      50,
      0,
      44.482
    ],
    "0/50/direct": [
      250,
      250,
      0,
      471.228
    ],
    "0/50/gateway": [
      250,
      250,
      0,
      483.491
    ],
    "0/100/direct": [
      500,
      500,
      0,
      1444.926
    ],
    "0/100/gateway": [
      500,
      500,
      0,
      1679.021
    ],
    "0/250/direct": [
      1250,
      1249,
      0,
      2575.818
    ],
    "0/250/gateway": [
      1250,
      1006,
      161,
      3733.178
    ],
    "0/500/direct": [
      2500,
      2500,
      0,
      549.834
    ],
    "0/500/gateway": [
      2500,
      878,
      1622,
      821.691
    ],
    "0/1000/direct": [
      5000,
      5000,
      0,
      904.361
    ],
    "0/1000/gateway": [
      5000,
      640,
      4360,
      1053.259
    ],
    "1/1/direct": [
      5,
      5,
      0,
      260.214
    ],
    "1/1/gateway": [
      5,
      5,
      0,
      262.547
    ],
    "1/10/direct": [
      50,
      50,
      0,
      316.328
    ],
    "1/10/gateway": [
      50,
      50,
      0,
      316.687
    ],
    "1/50/direct": [
      250,
      250,
      0,
      468.558
    ],
    "1/50/gateway": [
      250,
      250,
      0,
      725.41
    ],
    "1/100/direct": [
      500,
      500,
      0,
      1443.056
    ],
    "1/100/gateway": [
      500,
      500,
      0,
      1486.451
    ],
    "1/250/direct": [
      1250,
      1250,
      0,
      3656.081
    ],
    "1/250/gateway": [
      1250,
      1250,
      0,
      3304.912
    ],
    "1/500/direct": [
      2500,
      2498,
      0,
      792.119
    ],
    "1/500/gateway": [
      2500,
      1216,
      1283,
      855.998
    ],
    "1/1000/direct": [
      5000,
      4705,
      0,
      963.08
    ],
    "1/1000/gateway": [
      5000,
      640,
      4045,
      1083.99
    ]
  },
  "queue": {
    "0/1000/gateway": [
      5000,
      1151,
      3849,
      1083.646
    ],
    "0/1000/queue936": [
      5000,
      4999,
      0,
      4969.168
    ]
  },
  "small": [
    [
      1,
      128,
      65.47,
      42.063
    ],
    [
      2,
      128,
      126.33,
      55.92
    ],
    [
      4,
      128,
      250.99,
      63.326
    ],
    [
      8,
      128,
      494.41,
      71.324
    ],
    [
      16,
      128,
      963.62,
      83.921
    ],
    [
      1,
      512,
      64.93,
      42.322
    ],
    [
      2,
      512,
      127.28,
      59.738
    ],
    [
      4,
      512,
      253.75,
      63.451
    ],
    [
      8,
      512,
      502.08,
      73.804
    ],
    [
      16,
      512,
      992.61,
      92.633
    ]
  ],
  "smallSlots": {
    "16": [
      [
        8,
        475.01,
        72.645
      ],
      [
        16,
        902.23,
        116.528
      ],
      [
        32,
        914.48,
        9125.74
      ]
    ],
    "32": [
      [
        8,
        507.06,
        72.367
      ],
      [
        16,
        1001.64,
        90.173
      ],
      [
        32,
        1950.34,
        120.758
      ]
    ]
  },
  "large": [
    [
      1,
      128,
      66.68,
      41.584
    ],
    [
      2,
      128,
      129.92,
      59.714
    ],
    [
      4,
      128,
      255.82,
      61.721
    ],
    [
      8,
      128,
      506.95,
      74.365
    ],
    [
      16,
      128,
      985.84,
      92.934
    ],
    [
      1,
      512,
      66.66,
      42.637
    ],
    [
      2,
      512,
      130.88,
      56.354
    ],
    [
      4,
      512,
      259.81,
      67.668
    ],
    [
      8,
      512,
      517.3,
      71.175
    ],
    [
      16,
      512,
      1025.48,
      95.451
    ]
  ],
  "largeSlots": {
    "16": [
      [
        8,
        485.38,
        105.253
      ],
      [
        16,
        936.07,
        127.178
      ],
      [
        32,
        935.63,
        9132.495
      ]
    ],
    "32": [
      [
        8,
        506.78,
        68.642
      ],
      [
        16,
        990.2,
        96.704
      ],
      [
        32,
        1924.5,
        149.228
      ]
    ]
  },
  "followUp": {
    "archive_sha256": "0083c25cd3e31b794f20ed2d01f99bf5644e52498a6fd2c895b5fcb27770e476",
    "small": {
      "agent": {
        "lookup_total": 6,
        "lookup_passed": 6,
        "completed": 6,
        "denial_total": 2,
        "denial_passed": 2,
        "denied": 2
      },
      "timing": {
        "buffered": {
          "direct": {
            "failed": 0,
            "elapsed_p95_ms": 1044.828,
            "serial_tokens_s": 63.15
          },
          "gateway": {
            "failed": 0,
            "elapsed_p95_ms": 1060.737,
            "serial_tokens_s": 62.51
          },
          "valid_pairs": 20,
          "paired_delta_p95_ms": 35.186
        },
        "stream": {
          "direct": {
            "failed": 0,
            "elapsed_p95_ms": 1034.971,
            "first_content_p95_ms": 44.638,
            "gap_p95_ms": 18.319
          },
          "gateway": {
            "failed": 0,
            "elapsed_p95_ms": 1040.92,
            "first_content_p95_ms": 52.051,
            "gap_p95_ms": 18.626
          },
          "valid_pairs": 20,
          "paired_delta_p95_ms": 34.993
        }
      }
    },
    "large": {
      "agent": {
        "lookup_total": 6,
        "lookup_passed": 6,
        "completed": 6,
        "denial_total": 2,
        "denial_passed": 2,
        "denied": 2
      },
      "timing": {
        "buffered": {
          "direct": {
            "failed": 0,
            "elapsed_p95_ms": 1029.465,
            "serial_tokens_s": 64.5
          },
          "gateway": {
            "failed": 0,
            "elapsed_p95_ms": 1055.844,
            "serial_tokens_s": 63.41
          },
          "valid_pairs": 20,
          "paired_delta_p95_ms": 54.672
        },
        "stream": {
          "direct": {
            "failed": 0,
            "elapsed_p95_ms": 1033.461,
            "first_content_p95_ms": 42.483,
            "gap_p95_ms": 18.351
          },
          "gateway": {
            "failed": 0,
            "elapsed_p95_ms": 1042.121,
            "first_content_p95_ms": 60.95,
            "gap_p95_ms": 18.776
          },
          "valid_pairs": 20,
          "paired_delta_p95_ms": 56.586
        }
      }
    },
    "expanded-v1": {
      "predictive": {
        "admitted": 600,
        "valid": 600,
        "small": 188,
        "strict": 538,
        "normalized": 549,
        "delta_pp": 0.667,
        "tokens": 49299,
        "p95_ms": 4974.79,
        "simulated_units": 1012,
        "paired_95_pp": [
          -0.833,
          2.167
        ]
      },
      "large": {
        "admitted": 600,
        "valid": 600,
        "small": 0,
        "strict": 389,
        "normalized": 545,
        "delta_pp": 0.0,
        "tokens": 49299,
        "p95_ms": 4974.79,
        "simulated_units": 1200,
        "paired_95_pp": [
          0.0,
          0.0
        ]
      },
      "matched": {
        "admitted": 600,
        "valid": 600,
        "small": 188,
        "strict": 358,
        "normalized": 484,
        "delta_pp": -10.167,
        "tokens": 49655,
        "p95_ms": 5105.46,
        "simulated_units": 1012,
        "paired_95_pp": [
          -12.667,
          -7.833
        ]
      }
    },
    "numeric-v2": {
      "predictive": {
        "admitted": 600,
        "valid": 600,
        "small": 188,
        "strict": 538,
        "normalized": 552,
        "delta_pp": 0.667,
        "tokens": 49299,
        "p95_ms": 4974.79,
        "simulated_units": 1012,
        "paired_95_pp": [
          -0.833,
          2.167
        ]
      },
      "large": {
        "admitted": 600,
        "valid": 600,
        "small": 0,
        "strict": 389,
        "normalized": 548,
        "delta_pp": 0.0,
        "tokens": 49299,
        "p95_ms": 4974.79,
        "simulated_units": 1200,
        "paired_95_pp": [
          0.0,
          0.0
        ]
      },
      "matched": {
        "admitted": 600,
        "valid": 600,
        "small": 188,
        "strict": 358,
        "normalized": 521,
        "delta_pp": -4.5,
        "tokens": 49655,
        "p95_ms": 5105.46,
        "simulated_units": 1012,
        "paired_95_pp": [
          -6.333,
          -2.667
        ]
      }
    }
  }
};
