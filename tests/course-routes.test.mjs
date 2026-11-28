import assert from 'node:assert/strict';
import test from 'node:test';
import { courses } from '../static/assets/js/data/courses.js';
import { pointToRouteDistanceKm, routeDistanceKm } from '../static/assets/js/core/geo.js';

test('catalog distances and start locations agree with the displayed walking routes', () => {
  for (const course of courses) {
    assert.deepEqual(course.coords[0], [course.lat, course.lng], course.id);
    const distance = routeDistanceKm(course.coords);
    assert.ok(Math.abs(course.distance - distance) <= 0.05, course.id);
    assert.equal(course.minDistance, Math.round(course.distance * 8) / 10, course.id);
    if (course.end.includes('복귀')) {
      assert.deepEqual(course.coords.at(-1), course.coords[0], course.id);
    }
  }
});

test('the Cheonjiyeon walk reaches the waterfall viewpoint before returning to the ticket office', () => {
  const { coords } = courses.find(course => course.id === 'cheonjiyeon-trek');
  assert.ok(pointToRouteDistanceKm(coords, [33.24642, 126.5551]) < 0.02);
  assert.deepEqual(coords[0], coords.at(-1));
});
