// BOUNCE: two balls are dropped at the start of every bar and bounce lower and faster until the next one.
// The value is the higher ball. On Level, Cutoff or a send: a ratchet that runs away.

// ---- play with these
const GRAVITY = 14;                                   // more: quicker
const BOUNCE = 0.8;                                   // how much speed is left after the floor, 0 to 1
const SECOND = 0.6;                                   // from how high the second ball falls

class Ball {
  height = 0;
  speed = 0;

  constructor(private readonly top: number) {}

  drop(): void {
    this.height = this.top;
    this.speed = 0;
  }

  move(beats: number): void {
    this.speed -= GRAVITY * beats;
    this.height += this.speed * beats;
    if (this.height < 0) {
      this.height = -this.height * BOUNCE;
      this.speed = -this.speed * BOUNCE;
    }
  }
}

const balls = [new Ball(1), new Ball(SECOND)];
let bar = -1;

export default (audio: Audio, clock: Clock) => {
  const now = Math.floor(clock.bars);
  if (now !== bar) balls.forEach((ball) => ball.drop());
  bar = now;
  balls.forEach((ball) => ball.move(clock.block));
  return Math.max(...balls.map((ball) => ball.height));
};
