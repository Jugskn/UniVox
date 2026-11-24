import type { Me, PublicSurvey, PublicSurveyDetail, QuestionRead, ResultsDocument } from "@/api/types";

export const participant: Me = {
  id: "u-1",
  email: "ana@cmu.edu.ph",
  display_name: "Ana Reyes",
  email_verified: true,
  membership: {
    member_type: "STUDENT",
    college_code: "CAS",
    college_name: "Arts and Sciences",
    year_level: 2,
    status: "ACTIVE",
  },
  roles: ["PARTICIPANT"],
  creator_organizations: [],
  date_joined: "2026-11-01T00:00:00Z",
};

export const creator: Me = {
  ...participant,
  id: "u-2",
  email: "cora@cmu.edu.ph",
  roles: ["PARTICIPANT", "SURVEY_CREATOR"],
  creator_organizations: [{ id: "org-1", name: "Demo Society", since: "2026-11-01T00:00:00Z" }],
};

export const admin: Me = { ...participant, id: "u-3", email: "ad@cmu.edu.ph", roles: ["ADMINISTRATOR"] };

export const questions: QuestionRead[] = [
  {
    id: "q1",
    position: 1,
    prompt: "How do you get to campus?",
    help_text: "",
    question_type: "SINGLE_CHOICE",
    is_required: true,
    options: [
      { id: "o1", position: 1, label: "Walk" },
      { id: "o2", position: 2, label: "Jeepney" },
    ],
    config: { selection: { min: 1, max: 1 } },
  },
  {
    id: "q2",
    position: 2,
    prompt: "Which services?",
    help_text: "",
    question_type: "MULTIPLE_CHOICE",
    is_required: false,
    options: [
      { id: "o3", position: 1, label: "Library" },
      { id: "o4", position: 2, label: "Clinic" },
      { id: "o5", position: 3, label: "Gym" },
    ],
    config: { selection: { min: 1, max: 2 } },
  },
  {
    id: "q3",
    position: 3,
    prompt: "Rate the Wi-Fi.",
    help_text: "",
    question_type: "RATING",
    is_required: true,
    options: [],
    config: { scale: { min: 1, max: 5 } },
  },
  {
    id: "q4",
    position: 4,
    prompt: "One word.",
    help_text: "",
    question_type: "SHORT_TEXT",
    is_required: true,
    options: [],
    config: { max_length: 10 },
  },
  {
    id: "q5",
    position: 5,
    prompt: "Anything else?",
    help_text: "",
    question_type: "LONG_TEXT",
    is_required: false,
    options: [],
    config: { max_length: 2000 },
  },
];

export function survey(overrides: Partial<PublicSurvey> = {}): PublicSurvey {
  return {
    id: "s-1",
    title: "Campus life check-in",
    description: "A short check-in.",
    language: "en",
    organization_detail: { id: "org-1", name: "Demo Society", acronym: "DS" },
    status: "ACTIVE",
    starts_at: "2026-11-20T00:00:00Z",
    ends_at: "2026-11-27T00:00:00Z",
    accepting_responses: true,
    cover: null,
    question_count: 5,
    eligibility: {
      member_types: ["STUDENT"],
      colleges: [],
      year_levels: [],
      label: "Students of every college",
    },
    viewer_eligibility: {
      status: "ELIGIBLE",
      reasons: [],
      can_participate: true,
      accepting_responses: true,
      state_reason: null,
    },
    viewer_participation: "NOT_PARTICIPATED",
    results: { timing: "LIVE", audience: "EVERYONE", text_responses: "PRIVATE" },
    allow_response_revision: true,
    ...overrides,
  } as PublicSurvey;
}

export function surveyDetail(overrides: Partial<PublicSurveyDetail> = {}): PublicSurveyDetail {
  return {
    ...survey(),
    questions_available: true,
    questions,
    methodology_note: "Voluntary survey.",
    ...overrides,
  } as PublicSurveyDetail;
}

export function released(count = 7): ResultsDocument {
  return {
    survey: "s-1",
    status: "ACTIVE",
    source: "LIVE",
    suppressed: false,
    respondents: { count, suppressed: false, minimum: 5 },
    questions: [
      {
        id: "q1",
        position: 1,
        prompt: "How do you get to campus?",
        question_type: "SINGLE_CHOICE",
        is_required: true,
        suppressed: false,
        answered: count,
        options: [
          { id: "o1", label: "Walk", count: 4, percent: 57.1 },
          { id: "o2", label: "Jeepney", count: 3, percent: 42.9 },
        ],
      },
      {
        id: "q3",
        position: 3,
        prompt: "Rate the Wi-Fi.",
        question_type: "RATING",
        is_required: true,
        suppressed: false,
        answered: count,
        rating: {
          distribution: [1, 2, 3, 4, 5].map((v) => ({
            value: v,
            count: v === 4 ? count : 0,
            percent: v === 4 ? 100 : 0,
          })),
          mean: 4,
          median: 4,
          scale: { min: 1, max: 5 },
        },
      },
      {
        id: "q5",
        position: 5,
        prompt: "Anything else?",
        question_type: "LONG_TEXT",
        is_required: false,
        suppressed: true,
        answered: null,
      },
    ],
    methodology_note: "Voluntary-response survey.",
    basis_note: "Counts include each respondent once.",
    access: { oversight: false, reason: "allowed" },
  };
}

export function withheld(): ResultsDocument {
  const doc = released();
  return {
    ...doc,
    suppressed: true,
    respondents: { count: null, suppressed: true, minimum: 5 },
    questions: doc.questions.map((q) => ({
      id: q.id,
      position: q.position,
      prompt: q.prompt,
      question_type: q.question_type,
      is_required: q.is_required,
      suppressed: true,
      answered: null,
    })),
  };
}
