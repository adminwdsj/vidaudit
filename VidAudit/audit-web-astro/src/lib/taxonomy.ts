import type { ContentCategory, TargetAgeBand } from './report-types';

export interface TaxonomyOption {
  value: string;
  label: string;
}

export const CONTENT_CATEGORY_OPTIONS: Array<{ value: ContentCategory; label: string }> = [
  { value: 'games', label: '游戏' },
  { value: 'kids', label: '少儿' },
  { value: 'story', label: '剧情演绎' },
  { value: 'challenge', label: '挑战实验' },
  { value: 'education', label: '知识教育' },
  { value: 'entertainment', label: '生活娱乐' },
  { value: 'performance', label: '音乐表演' },
  { value: 'uncategorized', label: '待归类' },
];

export const TARGET_AGE_BAND_OPTIONS: Array<{ value: TargetAgeBand; label: string }> = [
  { value: '3-6', label: '3-6 岁' },
  { value: '6-10', label: '6-10 岁' },
  { value: '10-14', label: '10-14 岁' },
  { value: '14+', label: '14 岁以上' },
  { value: 'unknown', label: '未标注' },
];

export const CONTENT_SUBCATEGORY_OPTIONS: Record<ContentCategory, TaxonomyOption[]> = {
  games: [
    { value: 'minecraft', label: 'Minecraft' },
    { value: 'roblox', label: 'Roblox' },
    { value: 'simulation', label: '模拟经营' },
    { value: 'battle', label: '对战闯关' },
    { value: 'other_games', label: '其他游戏' },
  ],
  kids: [
    { value: 'toys', label: '玩具' },
    { value: 'animation', label: '动画' },
    { value: 'nursery_rhymes', label: '儿歌' },
    { value: 'bedtime_story', label: '启蒙故事' },
    { value: 'crafts', label: '手工互动' },
    { value: 'other_kids', label: '其他少儿' },
  ],
  story: [
    { value: 'roleplay', label: '角色扮演' },
    { value: 'serial_story', label: '连续剧情' },
    { value: 'twist_story', label: '反转短剧' },
    { value: 'family_school', label: '校园家庭' },
    { value: 'other_story', label: '其他剧情' },
  ],
  challenge: [
    { value: 'extreme_challenge', label: '极限挑战' },
    { value: 'building_challenge', label: '建造挑战' },
    { value: 'prank', label: '恶作剧整活' },
    { value: 'science_experiment', label: '科学实验' },
    { value: 'other_challenge', label: '其他挑战' },
  ],
  education: [
    { value: 'science', label: '科普' },
    { value: 'history', label: '历史' },
    { value: 'language', label: '语言' },
    { value: 'math_logic', label: '数学逻辑' },
    { value: 'study_method', label: '学习方法' },
    { value: 'other_education', label: '其他教育' },
  ],
  entertainment: [
    { value: 'vlog', label: 'Vlog' },
    { value: 'comedy', label: '搞笑' },
    { value: 'unboxing', label: '开箱' },
    { value: 'daily_life', label: '日常' },
    { value: 'other_entertainment', label: '其他娱乐' },
  ],
  performance: [
    { value: 'singing_dancing', label: '唱跳' },
    { value: 'instrumental', label: '演奏' },
    { value: 'stage_clip', label: '舞台片段' },
    { value: 'other_performance', label: '其他表演' },
  ],
  uncategorized: [{ value: 'uncategorized', label: '待归类' }],
};

const categoryLabelMap = Object.fromEntries(CONTENT_CATEGORY_OPTIONS.map((item) => [item.value, item.label])) as Record<ContentCategory, string>;
const ageBandLabelMap = Object.fromEntries(TARGET_AGE_BAND_OPTIONS.map((item) => [item.value, item.label])) as Record<TargetAgeBand, string>;
const subcategoryLabelMap = Object.values(CONTENT_SUBCATEGORY_OPTIONS).flat().reduce<Record<string, string>>((acc, item) => {
  acc[item.value] = item.label;
  return acc;
}, {});

export function getContentCategoryLabel(value: string | null | undefined): string {
  const key = (value || 'uncategorized') as ContentCategory;
  return categoryLabelMap[key] || categoryLabelMap.uncategorized;
}

export function getContentSubcategoryLabel(value: string | null | undefined): string {
  const key = String(value || 'uncategorized').trim();
  return subcategoryLabelMap[key] || '待归类';
}

export function getTargetAgeBandLabel(value: string | null | undefined): string {
  const key = (value || 'unknown') as TargetAgeBand;
  return ageBandLabelMap[key] || ageBandLabelMap.unknown;
}

export function getSubcategoryOptions(category: string | null | undefined): TaxonomyOption[] {
  const key = (category || 'uncategorized') as ContentCategory;
  return CONTENT_SUBCATEGORY_OPTIONS[key] || CONTENT_SUBCATEGORY_OPTIONS.uncategorized;
}
