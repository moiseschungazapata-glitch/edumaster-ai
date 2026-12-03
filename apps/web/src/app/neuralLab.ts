/** Small neural training lab. Generated examples never represent real learners. */
export type Features = [number, number, number, number];
type Example = { features: Features; label: number };
export type Network = { first: number[][]; firstBias: number[]; second: number[][]; secondBias: number[]; output: number[]; outputBias: number };
export type TrainingResult = { network: Network; history: { epoch: number; trainLoss: number; validationLoss: number }[]; trainSize: number; validationSize: number; testSize: number; testAccuracy: number; baselineAccuracy: number; testLoss: number; seed: number };

function random(seed: number) {
  let state = seed >>> 0;
  return () => { state = (1664525 * state + 1013904223) >>> 0; return state / 4294967296; };
}
function generate(seed: number) {
  const rng = random(seed);
  const examples: Example[] = [];
  for (let index = 0; index < 600; index++) {
    const features: Features = [rng(), rng(), rng(), rng()];
    const [progress, assessment, visits, inactivity] = features;
    const signal = 3.2 * progress + 2.2 * assessment + 1.1 * visits - 2.2 * inactivity + 1.1 * progress * visits - 2.1;
    const probability = 1 / (1 + Math.exp(-signal));
    examples.push({ features, label: rng() < probability ? 1 : 0 });
  }
  // A seeded shuffle keeps the three partitions independent and reproducible.
  for (let index = examples.length - 1; index > 0; index--) {
    const other = Math.floor(rng() * (index + 1));
    [examples[index], examples[other]] = [examples[other], examples[index]];
  }
  return { train: examples.slice(0, 420), validation: examples.slice(420, 510), test: examples.slice(510) };
}
function initial(seed: number): Network {
  const rng = random(seed ^ 0x5f3759df);
  const weight = () => (rng() - .5) * .7;
  return { first: Array.from({ length: 12 }, () => Array.from({ length: 4 }, weight)), firstBias: Array(12).fill(0),
    second: Array.from({ length: 6 }, () => Array.from({ length: 12 }, weight)), secondBias: Array(6).fill(0),
    output: Array.from({ length: 6 }, weight), outputBias: 0 };
}
export function createLabNetwork(seed = 27) { return initial(seed); }
function forward(network: Network, features: Features) {
  const input = features.map(value => value - .5);
  const hidden1 = network.first.map((weights, index) => Math.tanh(weights.reduce((sum, value, i) => sum + value * input[i], network.firstBias[index])));
  const hidden2 = network.second.map((weights, index) => Math.tanh(weights.reduce((sum, value, i) => sum + value * hidden1[i], network.secondBias[index])));
  const logit = network.output.reduce((sum, value, i) => sum + value * hidden2[i], network.outputBias);
  const probability = 1 / (1 + Math.exp(-logit));
  return { input, hidden1, hidden2, probability };
}
export function predictLab(network: Network, features: Features) { return forward(network, features).probability; }
export function inspectLab(network: Network, features: Features) {
  const result = forward(network, features);
  return { activations: [features, result.hidden1, result.hidden2, [result.probability]],
    weights: [network.first, network.second, [network.output]] };
}
function loss(network: Network, examples: Example[]) {
  return examples.reduce((sum, { features, label }) => {
    const p = Math.min(1 - 1e-7, Math.max(1e-7, predictLab(network, features)));
    return sum - label * Math.log(p) - (1 - label) * Math.log(1 - p);
  }, 0) / examples.length;
}
function step(network: Network, { features, label }: Example, rate: number) {
  const { input, hidden1, hidden2, probability } = forward(network, features);
  const delta = probability - label;
  const delta2 = hidden2.map((value, j) => delta * network.output[j] * (1 - value * value));
  const delta1 = hidden1.map((value, i) => network.second.reduce((sum, row, j) => sum + delta2[j] * row[i], 0) * (1 - value * value));
  for (let j = 0; j < 6; j++) network.output[j] -= rate * delta * hidden2[j];
  network.outputBias -= rate * delta;
  for (let j = 0; j < 6; j++) {
    for (let i = 0; i < 12; i++) network.second[j][i] -= rate * delta2[j] * hidden1[i];
    network.secondBias[j] -= rate * delta2[j];
  }
  for (let j = 0; j < 12; j++) {
    for (let i = 0; i < 4; i++) network.first[j][i] -= rate * delta1[j] * input[i];
    network.firstBias[j] -= rate * delta1[j];
  }
}
export async function trainLab(seed = 27, onProgress?: (epoch: number, network: Network) => void, signal?: AbortSignal): Promise<TrainingResult> {
  const { train, validation, test } = generate(seed);
  const network = initial(seed);
  const rng = random(seed ^ 0x12345678);
  const history: TrainingResult['history'] = [];
  let bestLoss = Infinity;
  let best = structuredClone(network);
  let stale = 0;
  for (let epoch = 1; epoch <= 120; epoch++) {
    if (signal?.aborted) throw new DOMException('Entrenamiento cancelado', 'AbortError');
    for (let i = train.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [train[i], train[j]] = [train[j], train[i]];
    }
    for (const example of train) step(network, example, .035);
    if (epoch % 5 === 0 || epoch === 1) {
      const trainLoss = loss(network, train);
      const validationLoss = loss(network, validation);
      history.push({ epoch, trainLoss, validationLoss });
      if (validationLoss < bestLoss - .0005) { bestLoss = validationLoss; best = structuredClone(network); stale = 0; }
      else stale++;
      onProgress?.(epoch, structuredClone(network));
      // Yield to the browser so progress and cancellation remain responsive.
      await new Promise<void>(resolve => setTimeout(resolve, 130));
      if (stale >= 8) break;
    }
  }
  const trainingPositives = train.filter(example => example.label === 1).length;
  const majorityClass = Number(trainingPositives >= train.length / 2);
  const baselineCorrect = test.filter(example => example.label === majorityClass).length;
  const correct = test.filter(example => Number(predictLab(best, example.features) >= .5) === example.label).length;
  return { network: best, history, trainSize: train.length, validationSize: validation.length, testSize: test.length,
    testAccuracy: correct / test.length, baselineAccuracy: baselineCorrect / test.length,
    testLoss: loss(best, test), seed };
}
