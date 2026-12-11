// Сгенерировано scripts/contracts.py из app.openapi().

export interface AccessToken {
  access_token: string;
  token_type?: "bearer";
}

export interface Answer {
  revision: number;
  question_id: string;
  option_id: string;
}

export interface AttemptCounts {
  total_attempts: number;
  completed_tests: number;
  active_attempts: number;
  abandoned_attempts: number;
}

export interface Availability {
  subject_id: string | null;
  bank: "main" | "extra";
  available: number;
  presets: Array<number>;
}

export interface Change {
  revision: number;
}

export interface ChapterDetail {
  available_lessons?: number;
  completed_lessons?: number;
  total_source_questions?: number;
  covered_source_questions?: number;
  id: string;
  title: string;
  lessons: Array<LessonState>;
  remaining_lessons: number;
  reading_percent: number | null;
  coverage_percent: number | null;
}

export interface ChapterSummary {
  id: string;
  title: string;
  status: string;
  position: number;
  lesson_count: number;
}

export interface ChapterTheoryResponse {
  id: string;
  title: string;
  position: number;
  lessons: Array<LessonResponse>;
}

export interface Confirmation {
  attempt: State;
  question: Question;
}

export interface Counts {
  active: number;
  resolved: number;
  ever_incorrect: number;
  resolution_percent: number | null;
}

export interface Dashboard {
  profile: Profile;
  progress: Metrics;
  subjects: Array<Scope>;
  continue_at: LessonState | null;
  resumable_quiz: State | null;
  quiz_coverage_percent: number | null;
  accuracy_percent: number | null;
  current_streak: number;
  completed_test_count: number;
  recent_activity: Array<Record<string, unknown>>;
  recent_results: Array<HistoryItem>;
  weak_subjects: Array<Topic>;
  mistakes: Counts;
}

export interface Feedback {
  lesson_id: string;
  concept_id: string;
  correct_option_id: string;
  is_correct?: boolean | null;
  explanations: Record<string, string>;
  subject_id: string;
  theory_url: string;
}

export interface Finish {
  revision: number;
  early?: boolean;
}

export interface HealthResponse {
  status: "ok";
  database: "connected";
}

export interface HistoryItem {
  id: string;
  subject_id: string | null;
  subject_label: string;
  included_subjects: Array<string>;
  mode: "practice" | "exam";
  bank: "main" | "extra";
  attempt_type: string;
  total: number;
  answered: number;
  unanswered: number;
  status: "active" | "completed" | "abandoned";
  correct: number | null;
  incorrect: number | null;
  completion_percent: number | null;
  accuracy_percent: number | null;
  final_score: number | null;
  duration_seconds: number;
  started_at: string;
  finished_at: string | null;
}

export type JsonValue = unknown;
export interface LessonResponse {
  id: string;
  version: number;
  title: string;
  overview: string;
  practice: string;
  position: number;
  concepts: Array<TheoryConceptResponse>;
}

export interface LessonState {
  lesson_id: string;
  chapter_id: string;
  subject_id: string;
  title: string;
  status?: "not_started" | "in_progress" | "completed";
  concept_id?: string | null;
  revision?: number;
  first_opened_at?: string | null;
  last_opened_at?: string | null;
  completed_at?: string | null;
}

export interface LessonSummary {
  id: string;
  title: string;
  position: number;
  version: number;
}

export interface Metrics {
  available_lessons?: number;
  completed_lessons?: number;
  total_source_questions?: number;
  covered_source_questions?: number;
  remaining_lessons: number;
  reading_percent: number | null;
  coverage_percent: number | null;
}

export interface Mistake {
  lesson_id: string;
  concept_id: string;
  question_id: string;
  bank: "main" | "extra";
  subject_id: string;
  chapter_id: string;
  prompt: string;
  correct: number;
  incorrect: number;
  status: "active" | "resolved";
  resolved_at: string | null;
  last_mistake_at: string;
  last_graded_at: string;
  last_attempt_id: string;
  last_position: number;
  last_version: number;
  last_incorrect_attempt_id: string;
  last_incorrect_position: number;
  available: boolean;
  theory_url: string;
}

export interface Navigate {
  revision: number;
  position: number;
}

export interface Option {
  id: string;
  text: string;
}

export interface Performance {
  source_question_id: number;
  question: string;
  subject_id: string;
  chapter_id: string | null;
  concept_id: string | null;
  last_question_id: string | null;
  last_version: number | null;
  last_attempted_at: string | null;
  latest_result: boolean | null;
  times_attempted: number;
  correct: number;
  incorrect: number;
  accuracy_percent: number | null;
  consecutive_correct: number;
}

export interface Point {
  start: string;
  from_date: string;
  through_date: string;
  answered: number;
  correct: number;
  incorrect: number;
  completed_tests: number;
  lesson_completions: number;
  new_questions: number;
  unique_covered: number;
  coverage_percent: number | null;
  accuracy_percent: number | null;
}

export interface Profile {
  id: string;
  telegram_id: number;
  username: string | null;
  first_name: string | null;
  last_name: string | null;
  photo_url: string | null;
  language_code: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string;
}

export interface Question {
  position: number;
  question_id: string;
  prompt: string;
  code?: JsonValue;
  options: Array<Option>;
  selected_option_id?: string | null;
  feedback?: Feedback | null;
}

export interface ReadingUpdate {
  revision: number;
  completed?: boolean | null;
  concept_id?: string | null;
}

export interface Recommendations {
  weak: Array<Topic>;
  strong: Array<Topic>;
}

export interface Report {
  bank: "main" | "extra";
  theory: Scope | Metrics;
  submitted_answers: number;
  graded_answers: number;
  correct: number;
  incorrect: number;
  unique_attempted: number;
  unique_graded: number;
  graded_coverage_percent: number | null;
  unique_correct: number;
  completed_tests: number;
  unanswered_completed: number;
  recent_graded: number;
  recent_correct: number;
  available_quiz_questions: number;
  accuracy_percent: number | null;
  coverage_percent: number | null;
  recent_accuracy_percent: number | null;
  comparable_scores: Scores | null;
  last_activity_at: string | null;
}

export interface Results {
  attempt: State;
  correct: number;
  incorrect: number;
  accuracy_percent: number | null;
  final_score_percent: number;
}

export interface Retake {
  request_key: string;
}

export interface ReviewStart {
  chapter_id?: string | null;
  from_attempt?: string | null;
  frequent?: boolean;
  request_key: string;
  bank?: "main" | "extra";
  subject_id?: string | null;
  count?: number | null;
}

export interface Scope {
  available_lessons?: number;
  completed_lessons?: number;
  total_source_questions?: number;
  covered_source_questions?: number;
  id: string;
  title: string;
  remaining_lessons: number;
  reading_percent: number | null;
  coverage_percent: number | null;
}

export interface Scores {
  mode: "practice" | "exam";
  included_subjects: Array<string>;
  configured_subject: string | null;
  total: number;
  requested_count: number | null;
  positions: number;
  samples: number;
  latest: number;
  best: number;
  average: number;
}

export interface Start {
  request_key: string;
  mode: "practice" | "exam";
  bank?: "main" | "extra";
  subject_id?: string | null;
  count?: number | null;
}

export interface State {
  id: string;
  subject_id?: string | null;
  included_subjects: Array<string>;
  mode: "practice" | "exam";
  bank: "main" | "extra";
  requested_count?: number | null;
  status: "active" | "completed" | "abandoned";
  total: number;
  answered: number;
  unanswered: number;
  completion_percent: number;
  position: number;
  revision: number;
  started_at: string;
  finished_at?: string | null;
  is_review: boolean;
  elapsed_seconds: number;
}

export interface Streak {
  current: number;
  longest: number;
  active_days: number;
  last_activity_date: string | null;
}

export interface SubjectCounts {
  active: number;
  resolved: number;
  ever_incorrect: number;
  resolution_percent: number | null;
  subject_id: string;
}

export interface SubjectDetail {
  available_lessons?: number;
  completed_lessons?: number;
  total_source_questions?: number;
  covered_source_questions?: number;
  id: string;
  title: string;
  chapters: Array<Scope>;
  remaining_lessons: number;
  reading_percent: number | null;
  coverage_percent: number | null;
}

export interface SubjectSummary {
  id: string;
  title: string;
  position: number;
  source_question_count: number;
  published_question_count: number;
  chapters: Array<ChapterSummary>;
}

export interface SubjectTheoryResponse {
  id: string;
  title: string;
  chapters: Array<ChapterTheoryResponse>;
}

export interface TelegramLogin {
  initData: string;
}

export interface TheoryConceptResponse {
  id: string;
  title: string;
  explanation: string;
  details: string;
  common_mistake: string;
  example: Record<string, unknown>;
  table: Record<string, unknown> | null;
  interview: Record<string, unknown>;
  references: Array<string>;
  source_question_ids: Array<number>;
}

export interface Topic {
  scope: string;
  title: string;
  graded_answers: number;
  unique_attempted: number;
  coverage_percent: number;
  graded_coverage_percent: number;
  unique_graded: number;
  accuracy_percent: number;
  recent_graded: number;
  recent_accuracy_percent: number;
}

export interface StatisticsOverview {
  bank: "main" | "extra";
  theory: Scope | Metrics;
  submitted_answers: number;
  graded_answers: number;
  correct: number;
  incorrect: number;
  unique_attempted: number;
  unique_graded: number;
  graded_coverage_percent: number | null;
  unique_correct: number;
  completed_tests: number;
  unanswered_completed: number;
  recent_graded: number;
  recent_correct: number;
  available_quiz_questions: number;
  accuracy_percent: number | null;
  coverage_percent: number | null;
  recent_accuracy_percent: number | null;
  comparable_scores: Scores | null;
  last_activity_at: string | null;
  total_attempts: number;
  active_attempts: number;
  abandoned_attempts: number;
  all_banks: AttemptCounts;
  elapsed_seconds: number;
  avg_completed_seconds: number | null;
}

export interface MistakeOverview {
  active: number;
  resolved: number;
  ever_incorrect: number;
  resolution_percent: number | null;
  subjects: Array<SubjectCounts>;
  frequently_missed: Array<Mistake>;
  recently_resolved: Array<Mistake>;
}
