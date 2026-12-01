// TypeScript interfaces matching the /api/v2/geometry 2D architectural preview payload.

export interface GeometryBounds2D {
  min_x: number;
  max_x: number;
  min_y: number;
  max_y: number;
}

export interface SectionBounds2D {
  min_x: number;
  max_x: number;
  min_z: number;
  max_z: number;
}

export interface WallLayer2D {
  material: string;
  role: string | null;
  thickness_m: number;
}

export interface PlanChamber2D {
  name: string;
  plan: string | null;
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  z_floor: number;
  z_top: number | null;
  width_m: number | null;
  length_m: number | null;
  diameter_m: number | null;
  sides: number | null;
  polygon: number[][];
  wall_layers: WallLayer2D[];
}

export interface SectionRoof2D {
  name: string;
  form: string | null;
  profile: string | null;
  over: string[];
  span_m: number | null;
  rise_m: number | null;
  z_springing: number | null;
  z_crown: number | null;
  thickness_m: number;
  intrados: number[][];
  extrados: number[][];
  layers: WallLayer2D[];
}

export interface Firebox2D {
  name: string;
  role: string | null;
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  z_floor: number;
  z_top: number | null;
}

export interface BagWall2D {
  name: string;
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  z_foot: number | null;
  z_top: number | null;
  thickness_m: number | null;
}

export interface Chimney2D {
  name: string;
  shape: string | null;
  x_centre: number | null;
  y_centre: number | null;
  width_m: number | null;
  depth_m: number | null;
  diameter_m: number | null;
  z_foot: number | null;
  z_top: number | null;
  height_m: number | null;
}

export interface DimensionCallout2D {
  label: string;
  value_m: number;
  view: "plan" | "section";
}

export interface V2GeometryPreview {
  id: string;
  name: string;
  units: string;
  plan_bounds: GeometryBounds2D | null;
  section_bounds: SectionBounds2D | null;
  chambers: PlanChamber2D[];
  roofs: SectionRoof2D[];
  fireboxes: Firebox2D[];
  bag_walls: BagWall2D[];
  chimneys: Chimney2D[];
  dimensions: DimensionCallout2D[];
  missing: { path: string; reason: string }[];
}
